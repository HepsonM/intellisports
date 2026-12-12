"""Revisão das estratégias: corte automático e análise dos "analistas" (pedido do usuário em 09/12/2026).

Vale só para o que é descritivo e tem o resultado à mostra: cada regra ao vivo (Diário), o Diário pré-live de cada
família e as Múltiplas de cada família. Os estudos pré-registrados ficam de fora (o resultado deles é lacrado até a
regra de parada).

**Corte automático** (como o monitor de drift da Fase 8): com 100+ entradas decididas, acerto abaixo do que a casa
sem margem previa (teste z unilateral, p < 0,05) e lucro negativo, a estratégia é desligada sozinha: a regra ao vivo
fica inativa; o Diário e as Múltiplas da família param de registrar entradas. Volta só com ação do usuário.

**Analistas** (pedido: "passar pelos analistas para investigar o motivo do red e sugerir melhorias"):
- o **código** decompõe o resultado: quanto do prejuízo é a margem (o que se perderia se a casa sem margem estivesse
  certa) e quanto é acerto abaixo da casa; recortes por faixa de odd, minuto, placar, mercado, casa, liga e diferença
  do modelo contra a casa; primeira metade contra a segunda;
- as **propostas** saem de regras fixas no código (recorte com acerto bem abaixo da casa → testar a versão sem ele;
  acerto igual ao da casa → o prejuízo é a margem e nenhum filtro cria vantagem). O Claude só explica, em português,
  o que os números mostram e o que cada proposta faria; ele não cria propostas nem decide (regra 3);
- **aprovar** uma proposta é decisão do usuário. Numa regra ao vivo, vira uma regra nova (soma 1 no N; a antiga é
  desligada); no Diário e nas Múltiplas, vira um ajuste da família. Tudo o que foi visto nos mesmos jogos é hipótese:
  só vale a validação nos jogos seguintes.

**Quando roda:** o corte, todo dia; a revisão, uma vez por semana para as estratégias no vermelho com 30+ entradas
(no máximo 6 textos do Claude por semana) e na hora de um corte.
"""

import json
import math
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.config import Settings
from intellisports.domain.markets import FAMILIES, MULTIPLE_FAMILY, family_of
from intellisports.models import (
    AlertRule,
    Match,
    MultipleEntry,
    PreliveJournalEntry,
    StrategyReview,
    StrategyState,
    User,
    as_utc,
)
from intellisports.services import alerts, journal, llm, notifications, professor, risk
from intellisports.services.leagues import LEAGUES

CUT_MIN_ENTRIES = 100
CUT_Z = -1.645  # unilateral, p < 0,05
REVIEW_MIN_ENTRIES = 30
WEEKLY_MAX_TEXTS = 6
SEGMENT_MIN = 20
SEGMENT_Z = -1.96  # mais exigente que o corte: são muitos recortes olhados de uma vez
LINK = "/resultados/revisao"

ODD_BANDS = ((1.01, 1.50), (1.50, 1.80), (1.80, 2.20), (2.20, 3.00), (3.00, 99.0))
MINUTE_BANDS = ((0, 16), (16, 31), (31, 46), (46, 61), (61, 76), (76, 91), (91, 130))  # [de, até)
EDGE_BANDS = ((0.0, 0.08), (0.08, 0.12), (0.12, 0.20), (0.20, 1.0))  # modelo − casa sem margem


@dataclass
class Obs:
    at: datetime
    profit: float
    odd: float
    house: float  # chance que a casa sem margem dava
    dims: dict[str, str] = field(default_factory=dict)


@dataclass
class Unit:
    key: str
    kind: str  # rule | journal | multiple
    label: str
    active: bool
    rows: list[Obs]
    rule: AlertRule | None = None


# --- Recortes -------------------------------------------------------------------------------------------------------


def _band(value: float, bands: tuple[tuple[float, float], ...], fmt: Callable[[float, float], str]) -> str:
    for low, high in bands:
        if low <= value < high or (value == high and (low, high) == bands[-1]):
            return fmt(low, high)
    return fmt(*bands[-1])


def odd_band(odd: float) -> str:
    return _band(odd, ODD_BANDS, lambda lo, hi: f"odd {lo:.2f}+" if hi > 50 else f"odd {lo:.2f}–{hi:.2f}")


def minute_band(minute: int) -> str:
    return _band(minute, MINUTE_BANDS, lambda lo, hi: "acréscimos" if lo > 90 else f"{lo:g}'–{hi - 1:g}'")


def edge_band(edge: float) -> str:
    return _band(edge, EDGE_BANDS, lambda lo, hi: f"+{lo * 100:.0f} pts ou mais" if hi >= 1 else
                 f"+{lo * 100:.0f} a +{hi * 100:.0f} pts")  # fmt: skip


def _score_state(score: str) -> str:
    try:
        home, away = (int(x) for x in score.split("×"))
    except ValueError:
        return "?"
    return "empate" if home == away else ("mandante à frente" if home > away else "visitante à frente")


DIMENSIONS = {
    "odd": "Faixa de odd",
    "minute": "Minuto da entrada",
    "score": "Placar na entrada",
    "market": "Mercado",
    "side": "Lado",
    "book": "Casa da odd",
    "edge": "Diferença do modelo contra a casa",
    "league": "Competição",
    "legs": "Pernas da múltipla",
}


# --- Estratégias e entradas -----------------------------------------------------------------------------------------


def _league(code: str) -> str:
    return LEAGUES[code].name if code in LEAGUES else code


def _state(db: Session, key: str) -> StrategyState | None:
    return db.get(StrategyState, key)


def is_cut(db: Session, key: str) -> bool:
    state = _state(db, key)
    return state is not None and state.cut_at is not None


def adjustments(db: Session, key: str) -> dict[str, Any]:
    state = _state(db, key)
    return dict(state.adjustments or {}) if state is not None else {}


def allows(adj: dict[str, Any], *, odd: float, market: str = "", book: str = "", edge: float | None = None) -> bool:
    """Os ajustes aprovados de uma família (Diário pré-live ou Múltiplas) deixam passar este candidato?"""
    if adj.get("min_odd") is not None and odd < float(adj["min_odd"]):
        return False
    if adj.get("max_odd") is not None and odd >= float(adj["max_odd"]):
        return False
    if market and market in adj.get("excluded_markets", []):
        return False
    if book and book in adj.get("excluded_books", []):
        return False
    return not (edge is not None and adj.get("max_edge") is not None and edge >= float(adj["max_edge"]))


def units(db: Session, user_id: uuid.UUID) -> list[Unit]:
    from intellisports.services import multiples, prelive_journal  # tardia: o diário importa as linhas

    out: dict[str, Unit] = {}
    rules = {r.id: r for r in db.scalars(select(AlertRule).where(AlertRule.user_id == user_id))}
    for e in journal.entries(db, user_id, None, limit=100_000):
        rule = rules.get(e.rule_id)
        if rule is None or (rule.config or {}).get("kind") == "prelive":
            continue
        unit = out.setdefault(
            f"rule:{rule.id}", Unit(f"rule:{rule.id}", "rule", f"Regra ao vivo · {rule.name}", rule.active, [], rule)
        )
        if e.profit is None or e.odd is None or e.fair is None or e.status == "devolvida":
            continue
        unit.rows.append(
            Obs(
                e.at,
                float(e.profit),
                float(e.odd),
                float(e.fair),
                {
                    "odd": odd_band(e.odd),
                    "minute": minute_band(e.minute),
                    "score": _score_state(e.score),
                    "market": alerts.TARGETS.get(e.market or "", e.market or "?"),
                    "league": _league(e.league),
                },
            )  # fmt: skip
        )
    joined = select(Match.id, Match.league).join(PreliveJournalEntry, PreliveJournalEntry.match_id == Match.id)
    leagues: dict[int, str] = {mid: code for mid, code in db.execute(joined)}
    for fam in ("escanteios", "cartoes", "chutes"):
        key = f"journal:{fam}"
        out[key] = Unit(key, "journal", f"Diário pré-live · {FAMILIES[fam]}", not is_cut(db, key), [])
    # Só o diário do sistema: o método do usuário tem o próprio critério pré-registrado (100 entradas).
    system = select(PreliveJournalEntry).where(
        PreliveJournalEntry.profit.is_not(None), PreliveJournalEntry.method == "system"
    )
    for row in db.scalars(system):
        family = family_of(row.market)
        if row.void or family is None or f"journal:{family}" not in out:
            continue
        out[f"journal:{family}"].rows.append(
            Obs(
                as_utc(row.decided_at),
                float(row.profit or 0.0),
                row.odd,
                row.market_prob,
                {
                    "odd": odd_band(row.odd),
                    "market": prelive_journal.market_name(row.market),
                    "side": row.side,
                    "book": "Pinnacle" if row.book == "pinnacle" else "casa comum",
                    "edge": edge_band(row.edge),
                    "league": _league(leagues.get(row.match_id, "?")),
                },
            )  # fmt: skip
        )
    for fam_key in multiples.ACTIVE:
        key = f"multiple:{fam_key}"
        label = f"Múltiplas · {FAMILIES[MULTIPLE_FAMILY.get(fam_key, 'gols')]}"
        out[key] = Unit(key, "multiple", label, not is_cut(db, key), [])
    for m in db.scalars(select(MultipleEntry).where(MultipleEntry.profit.is_not(None))):
        key = f"multiple:{m.family}"
        if m.void or key not in out:
            continue
        out[key].rows.append(
            Obs(
                as_utc(m.decided_at),
                float(m.profit or 0.0),
                m.odd,
                m.market_prob,
                {
                    "odd": odd_band(m.odd),
                    "edge": edge_band(m.model_prob - m.market_prob),
                    "legs": f"{len(m.legs)} pernas",
                },
            )  # fmt: skip
        )
    return list(out.values())


# --- Números --------------------------------------------------------------------------------------------------------


def stats(rows: list[Obs]) -> dict[str, Any]:
    n = len(rows)
    wins = sum(1 for r in rows if r.profit > 0)
    expected = sum(r.house for r in rows)
    var = sum(r.house * (1 - r.house) for r in rows)
    z = (wins - expected) / math.sqrt(var) if var > 0 else 0.0
    units_ = sum(r.profit for r in rows)
    margin = sum(r.house * r.odd - 1 for r in rows)  # lucro se a casa sem margem estivesse certa (aproximado)
    return {
        "entries": n,
        "wins": wins,
        "expected_wins": round(expected, 1),
        "hit_rate": round(wins / n, 3) if n else None,
        "house_rate": round(expected / n, 3) if n else None,
        "z": round(z, 2),
        "p_below": round(0.5 * math.erfc(-z / math.sqrt(2)), 4) if n else None,  # P(acerto tão baixo | casa certa)
        "units": round(units_, 2),
        "roi": round(units_ / n, 4) if n else None,
        "avg_odd": round(sum(r.odd for r in rows) / n, 2) if n else None,
        "margin_units": round(margin, 2),
        "skill_units": round(units_ - margin, 2),
    }


def segments(rows: list[Obs]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for dim in DIMENSIONS:
        groups: dict[str, list[Obs]] = {}
        for r in rows:
            if dim in r.dims:
                groups.setdefault(r.dims[dim], []).append(r)
        if len(groups) < 2:
            continue
        items = []
        for value, group in groups.items():
            s = stats(group)
            s["value"] = value
            s["flag"] = (
                "below" if s["entries"] >= SEGMENT_MIN and s["z"] <= SEGMENT_Z
                else "above" if s["entries"] >= SEGMENT_MIN and s["z"] >= -SEGMENT_Z else None
            )  # fmt: skip
            items.append(s)
        out[dim] = sorted(items, key=lambda s: -s["entries"])
    return out


def _halves(rows: list[Obs]) -> list[dict[str, Any]]:
    rows = sorted(rows, key=lambda r: r.at)
    mid = len(rows) // 2
    return [stats(rows[:mid]), stats(rows[mid:])] if mid >= 10 else []


def cut_due(s: dict[str, Any]) -> bool:
    return bool(s["entries"] >= CUT_MIN_ENTRIES and s["z"] <= CUT_Z and s["units"] < 0)


def _num(value: float) -> str:
    """Unidades com sinal e vírgula decimal (texto em português)."""
    return f"{value:+.1f}".replace(".", ",")


# --- Propostas (regras fixas; o Claude só explica) ------------------------------------------------------------------


def _band_bounds(value: str, dim: str) -> tuple[float, float] | None:
    bands = {"odd": ODD_BANDS, "minute": MINUTE_BANDS, "edge": EDGE_BANDS}.get(dim)
    fmt = {"odd": odd_band, "minute": lambda x: minute_band(int(x)), "edge": edge_band}.get(dim)
    if bands is None or fmt is None:
        return None
    return next(((lo, hi) for lo, hi in bands if fmt(lo) == value), None)


def _change_for(unit: Unit, dim: str, value: str, present: list[str]) -> dict[str, Any] | None:
    """O ajuste concreto que tira o recorte, quando ele existe na configuração da estratégia."""
    bounds = _band_bounds(value, dim)
    ordered = sorted((b for b in (_band_bounds(v, dim) for v in present) if b), key=lambda b: b[0])
    if unit.kind == "rule" and unit.rule is not None:
        config = alerts.RuleConfig.model_validate(unit.rule.config)
        if dim == "odd" and bounds and ordered and bounds == ordered[0]:
            return {"min_odd": max(bounds[1], config.min_odd or 0)}
        if dim == "minute" and bounds and ordered:
            if bounds == ordered[0] and bounds[1] <= config.minute_to:
                return {"minute_from": int(bounds[1])}
            if bounds == ordered[-1] and bounds[0] - 1 >= config.minute_from:
                return {"minute_to": int(bounds[0]) - 1}
        return None
    if dim == "odd" and bounds and ordered:
        if bounds == ordered[0]:
            return {"min_odd": bounds[1]}
        if bounds == ordered[-1]:
            return {"max_odd": bounds[0]}
    if dim == "edge" and bounds and ordered and bounds == ordered[-1]:
        return {"max_edge": bounds[0]}
    if unit.kind == "journal" and dim == "market":
        from intellisports.services import prelive_journal

        names = {prelive_journal.market_name(k): k for k in prelive_journal.all_market_keys()}
        return {"excluded_markets": [names[value]]} if value in names else None
    if unit.kind == "journal" and dim == "book":
        return {"excluded_books": ["pinnacle"]} if value == "Pinnacle" else None
    return None


def proposals(unit: Unit, overall: dict[str, Any], segs: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if overall["entries"] >= REVIEW_MIN_ENTRIES and overall["units"] < 0 and overall["z"] > CUT_Z:
        out.append({
            "kind": "margin",
            "title": "O prejuízo é a margem da casa, não um defeito de filtro",
            "detail": f"Acerto {overall['hit_rate']:.0%} contra {overall['house_rate']:.0%} que a casa sem margem já "
                      f"previa: a estratégia acerta o que o mercado acerta e paga a margem "
                      f"({_num(overall['margin_units'])} unidades esperadas). Filtrar recortes não cria vantagem; "
                      "a saída honesta é desligar quando chegar à amostra ou trazer informação que o mercado não tem.",
            "change": None,
        })  # fmt: skip
    for dim, items in segs.items():
        present = [s["value"] for s in items]
        for s in items:
            if s["flag"] != "below":
                continue
            rest = overall["units"] - s["units"]
            change = _change_for(unit, dim, s["value"], present)
            out.append({
                "kind": "remove_segment",
                "dimension": dim,
                "segment": s["value"],
                "title": f"Testar sem {DIMENSIONS[dim].lower()}: {s['value']}",
                "detail": f"Nesse recorte, {s['entries']} entradas acertaram {s['hit_rate']:.0%} contra "
                          f"{s['house_rate']:.0%} previstos pela casa ({_num(s['units'])} unidades). Sem ele, o resto "
                          f"somaria {_num(rest)} unidades. Visto depois, nos mesmos jogos: só vale se confirmar nos "
                          "jogos seguintes.",
                "change": change,
            })  # fmt: skip
    for p in out:
        p["status"] = "pending"
    return out


# --- Revisão --------------------------------------------------------------------------------------------------------

SYSTEM_PROMPT = """Você é o analista de desempenho de uma ferramenta pessoal de estudo do mercado de apostas em \
futebol, só com banca fictícia. Uma estratégia descritiva (regra ao vivo, diário pré-live ou múltiplas) está sendo \
revisada porque está no vermelho ou foi cortada.

Escreva em português do Brasil, para um leitor que entende de probabilidade mas não de apostas:
- use SOMENTE os números fornecidos; não calcule números novos nem invente dados;
- explique o motivo do vermelho separando duas coisas: a margem da casa (perda esperada mesmo acertando o que o \
mercado previa) e o acerto abaixo ou acima do que a casa previa;
- comente os recortes marcados como muito abaixo da casa e se a tendência mudou entre a primeira e a segunda metade;
- explique cada proposta listada (o que mudaria e o risco); NÃO crie propostas novas e não escolha por conta própria;
- seja honesto: muitos recortes olhados de uma vez sempre mostram algum ruim por acaso; tudo o que foi visto nos \
mesmos jogos só vale se confirmar em jogos novos e soma 1 no número de tentativas;
- nunca recomende apostar, aumentar aposta ou "recuperar perdas";
- parágrafos curtos, sem emojis, sem listas longas."""


def facts_of(unit: Unit) -> dict[str, Any]:
    overall = stats(unit.rows)
    segs = segments(unit.rows)
    facts: dict[str, Any] = {
        "estrategia": unit.label,
        "tipo": {"rule": "regra ao vivo", "journal": "diário pré-live", "multiple": "múltiplas"}[unit.kind],
        "ativa": unit.active,
        "geral": overall,
        "metades": _halves(unit.rows),
        "recortes": {DIMENSIONS[d]: items for d, items in segs.items()},
        "criterio_de_corte": f"{CUT_MIN_ENTRIES}+ entradas, acerto abaixo da casa com p < 0,05 e lucro negativo",
        "recortes_olhados": sum(len(v) for v in segs.values()),
    }
    if unit.rule is not None:
        facts["hipotese_registrada"] = unit.rule.hypothesis
    return facts


def review(
    db: Session,
    app_settings: Settings,
    user_id: uuid.UUID,
    unit: Unit,
    trigger: str,
    now: datetime,
    client_factory: Any = None,
) -> StrategyReview:
    facts = facts_of(unit)
    segs = segments(unit.rows)
    items = proposals(unit, facts["geral"], segs)
    row = StrategyReview(
        user_id=user_id, key=unit.key, label=unit.label[:160], created_at=now, trigger=trigger, facts=facts,
        proposals=items,
    )  # fmt: skip
    request = (
        "Investigue por que esta estratégia está no vermelho e explique as propostas listadas. "
        f"Propostas (só estas, numeradas): {[p['title'] for p in items] or 'nenhuma'}."
    )
    content = f"{request}\n\nFatos (JSON):\n{json.dumps(facts, ensure_ascii=False, sort_keys=True, indent=1)}"
    try:
        settings = llm.get_settings(db, user_id)
        kwargs = {"client_factory": client_factory} if client_factory else {}
        result = llm.ask_json(
            db, app_settings, user_id, "review", settings.professor_model, SYSTEM_PROMPT, content,
            professor.ProfessorText, now, max_tokens=6000, effort="low", **kwargs,
        )  # fmt: skip
        row.text = f"{result.data.title.strip()}\n\n{result.data.text.strip()}"
        row.model, row.cost_usd = result.model, result.cost_usd
    except llm.LlmError as exc:
        row.llm_error = getattr(exc, "code", "erro")[:40]
    db.add(row)
    db.commit()
    return row


def _cut(db: Session, unit: Unit, s: dict[str, Any], now: datetime) -> str:
    p_text = f"{s['p_below']:.3f}".replace(".", ",")
    reason = (
        f"Cortada em {now.astimezone(risk.BRASILIA):%d/%m/%Y %H:%M}: {s['entries']} entradas, acerto "
        f"{s['hit_rate']:.0%} contra {s['house_rate']:.0%} previstos pela casa (p = {p_text}), "
        f"{_num(s['units'])} unidades."
    )
    state = _state(db, unit.key) or StrategyState(key=unit.key, adjustments={})
    state.cut_at, state.cut_reason, state.updated_at = now, reason, now
    db.merge(state)
    if unit.rule is not None:
        unit.rule.active = False
    unit.active = False
    return reason


def run(db: Session, app_settings: Settings, now: datetime, client_factory: Any = None) -> str:
    """Corte diário e revisão semanal (uma por semana ISO de Brasília)."""
    cut = reviewed = 0
    week = professor.week_label(now)
    for user in db.scalars(select(User)):
        all_units = units(db, user.id)
        for unit in all_units:
            s = stats(unit.rows)
            if unit.active and cut_due(s):
                reason = _cut(db, unit, s, now)
                notifications.notify(db, user.id, "review", f"Estratégia cortada: {unit.label}", reason, LINK, now)
                db.commit()
                review(db, app_settings, user.id, unit, "cut", now, client_factory)
                cut += 1
        weekly = db.scalars(
            select(StrategyReview).where(StrategyReview.user_id == user.id, StrategyReview.trigger == "weekly")
        )
        if any((r.facts or {}).get("semana") == week for r in weekly):
            continue
        red = [u for u in all_units if u.active and len(u.rows) >= REVIEW_MIN_ENTRIES and stats(u.rows)["units"] < 0]
        red.sort(key=lambda u: stats(u.rows)["units"])
        for unit in red[:WEEKLY_MAX_TEXTS]:
            row = review(db, app_settings, user.id, unit, "weekly", now, client_factory)
            row.facts = {**row.facts, "semana": week}
            db.commit()
            reviewed += 1
        if not red:  # marca a semana mesmo sem nada no vermelho
            db.add(StrategyReview(user_id=user.id, key="none", label="Nada no vermelho com 30+ entradas",
                                  created_at=now, trigger="weekly", facts={"semana": week}, proposals=[]))  # fmt: skip
            db.commit()
    return f"{cut} cortada(s), {reviewed} revisão(ões) da semana {week}"


# --- Decisões do usuário --------------------------------------------------------------------------------------------


class ReviewError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


def decide(db: Session, user: User, review_id: int, index: int, approve: bool, now: datetime) -> dict[str, Any]:
    row = db.get(StrategyReview, review_id)
    if row is None or row.user_id != user.id or not 0 <= index < len(row.proposals):
        raise ReviewError("not_found", "Proposta não encontrada.")
    items = [dict(p) for p in row.proposals]  # cópia: JSON alterado no lugar não é gravado
    item = items[index]
    if item.get("status") != "pending":
        raise ReviewError("decided", "Esta proposta já foi decidida.")
    item["status"], item["decided_at"] = ("approved" if approve else "rejected"), now.isoformat()
    if approve and item.get("change"):
        item["applied"] = _apply(db, user, row, item, now)
    row.proposals = items
    db.commit()
    return item


def _apply(db: Session, user: User, row: StrategyReview, item: dict[str, Any], now: datetime) -> str:
    change: dict[str, Any] = item["change"]
    if row.key.startswith("rule:"):
        old = db.get(AlertRule, int(row.key.split(":", 1)[1]))
        if old is None:
            raise ReviewError("not_found", "Regra não encontrada.")
        config = alerts.RuleConfig.model_validate({**old.config, **change})
        rule = AlertRule(
            user_id=user.id,
            created_at=now,
            name=f"{old.name.split(' · revisão')[0]} · revisão {row.id}"[:120],
            hypothesis=(
                f"Variação da regra {old.id} proposta pela revisão dos analistas nº {row.id} "
                f"({item['title']}) e aprovada pelo usuário em {now.astimezone(risk.BRASILIA):%d/%m/%Y}. O recorte "
                "foi visto nos mesmos jogos: só vale a validação nos jogos depois desta data. Critério: 100 entradas, "
                "lucro médio > 0 com p < 0,05, prazo 31/05/2027."
            ),
            config=config.model_dump(),
            active=True,
        )
        db.add(rule)
        old.active = False
        db.flush()
        return f"regra nova {rule.id} registrada (soma 1 no N); regra {old.id} desligada"
    state = _state(db, row.key) or StrategyState(key=row.key, adjustments={})
    adj = dict(state.adjustments or {})
    for k, v in change.items():
        if isinstance(v, list):
            adj[k] = sorted(set(adj.get(k, [])) | set(v))
        elif k == "min_odd":
            adj[k] = max(float(v), float(adj.get(k) or 0))
        else:  # max_odd e max_edge: só apertam
            adj[k] = min(float(v), float(adj[k])) if adj.get(k) is not None else float(v)
    state.adjustments, state.updated_at = adj, now
    db.merge(state)
    return "ajuste da família gravado: vale para as entradas novas"


def restore(db: Session, user: User, key: str, now: datetime) -> None:
    state = _state(db, key)
    if state is None or state.cut_at is None:
        raise ReviewError("not_cut", "Esta estratégia não está cortada.")
    if key.startswith("rule:"):
        rule = db.get(AlertRule, int(key.split(":", 1)[1]))
        if rule is None or rule.user_id != user.id:
            raise ReviewError("not_found", "Regra não encontrada.")
        rule.active = True
    state.cut_at, state.restored_at, state.updated_at = None, now, now
    db.commit()


def view(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    query = select(StrategyReview).where(StrategyReview.user_id == user_id, StrategyReview.key != "none")
    reviews = list(db.scalars(query.order_by(StrategyReview.id.desc())))
    latest: dict[str, StrategyReview] = {}
    for r in reviews:
        latest.setdefault(r.key, r)
    out = []
    for unit in units(db, user_id):
        s = stats(unit.rows)
        state = _state(db, unit.key)
        last = latest.get(unit.key)
        if (not unit.rows or (not unit.active and not (state and state.cut_at))) and last is None:
            continue  # sem entradas, ou desligada pelo usuário e nunca revisada
        out.append({
            "key": unit.key,
            "kind": unit.kind,
            "label": unit.label,
            "active": unit.active,
            "stats": s,
            "cut_at": as_utc(state.cut_at).isoformat() if state and state.cut_at else None,
            "cut_reason": state.cut_reason if state and state.cut_at else None,
            "adjustments": (state.adjustments or {}) if state else {},
            "progress": min(1.0, s["entries"] / CUT_MIN_ENTRIES),
            "review": _review_json(last) if last else None,
        })  # fmt: skip
    out.sort(key=lambda u: (u["cut_at"] is None and u["review"] is None, not u["active"], u["stats"]["units"]))
    return {
        "rules": {
            "cut_min_entries": CUT_MIN_ENTRIES,
            "review_min_entries": REVIEW_MIN_ENTRIES,
            "weekly_max_texts": WEEKLY_MAX_TEXTS,
        },
        "strategies": out,
    }


def _review_json(r: StrategyReview) -> dict[str, Any]:
    return {
        "id": r.id,
        "created_at": as_utc(r.created_at).isoformat(),
        "trigger": r.trigger,
        "text": r.text,
        "llm_error": r.llm_error,
        "cost_usd": r.cost_usd,
        "proposals": r.proposals,
        "segments": r.facts.get("recortes", {}),
        "halves": r.facts.get("metades", []),
    }


def find_unit(db: Session, user_id: uuid.UUID, key: str) -> Unit | None:
    return next((u for u in units(db, user_id) if u.key == key), None)
