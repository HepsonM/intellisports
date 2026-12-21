"""Bancas fictícias por estratégia e o ranking (ideia do usuário em 28/11/2026: "a disputa de qual regra é lucrativa").

Cada estratégia (cada estudo, o Diário de cada família de mercado, as Múltiplas de cada família) tem a sua banca de
R$ 1.000 fictícios, com aposta fixa de 1% da banca inicial (R$ 10) por entrada. O ranking é a soma das entradas já
liquidadas desde o início da temporada. "Zerar" abre uma temporada nova; as anteriores ficam guardadas.

Honestidade embutida:
- com cerca de 20 estratégias disputando, alguma sempre lidera por sorte no começo. Cada uma traz a margem de erro do
  ROI e um rótulo de confiança; liderar o ranking não gera sinal (isso continua exigindo o critério do estudo);
- as famílias reprovadas no teste histórico (gols e resultado, modelo 4) levam essa marca.

**30/11/2026, Resultados redesenhado (opção A do usuário):** os estudos pré-registrados saíram daqui. O saldo deles à
mostra (desvio de 28/11, tarde) contradizia a regra registrada de guardar o total até a regra de parada e convidava a
parar cedo ou reinterpretar; eles ficam em Estudos só com o andamento. Ficam o Diário e as Múltiplas (descritivos),
sem posição nem ordem por saldo (a ordem é fixa por família; parados no fim), com o acerto contra o esperado pela casa,
o lucro em unidades com a faixa provável, a meta de amostra e o detalhe por mercado e por referência.
"""

import math
import uuid
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.domain.markets import ENTRY_KINDS, FAMILIES, MULTIPLE_FAMILY, MULTIPLE_LABEL, family_of
from intellisports.models import AlertRule, MultipleEntry, StrategySeason, as_utc
from intellisports.services import entries

BRASILIA = ZoneInfo("America/Sao_Paulo")

INITIAL = 1000.0
STAKE = 10.0  # 1% da banca inicial, fixo: o saldo é a soma direta das entradas
SMALL_SAMPLE = 50
TARGET = 300  # amostra para tirar conclusão (a mesma dos estudos)
FAMILY_ORDER = {"escanteios": 0, "cartoes": 1, "chutes": 2, "gols": 3, "resultado": 4}
KIND_ORDER = {"journal": 0, "multiple": 1, "rule": 2}
RULES_OFF_KEY = "rule:off"
PAUSED_MULTIPLES = {"goals", "wins"}  # sem múltiplas novas desde 30/11 (modelo de gols reprovado)
# Reprovados no teste histórico (modelo 4, 28/11/2026): os candidatos dessas famílias não têm valor provado.
FAILED_IN_HISTORY = {"gols", "resultado"}
FAILED_NOTE = "Reprovado no histórico: o modelo de gols e resultado perdeu para o mercado em 2018–2026 (CLV −5,2%)."
USER_METHOD_KEY = "journal:user_l10"
USER_METHOD_LABEL = "Diário · Seu método (últimos 10 jogos)"


def current_season(db: Session) -> StrategySeason:
    season = db.scalars(select(StrategySeason).order_by(StrategySeason.id.desc()).limit(1)).first()
    if season is None:
        season = StrategySeason(started_at=datetime(2026, 11, 25, tzinfo=UTC), note="Primeira temporada")
        db.add(season)
        db.commit()
    return season


def new_season(db: Session, now: datetime, note: str | None = None) -> StrategySeason:
    season = StrategySeason(started_at=now, note=(note or "").strip()[:200] or None)
    db.add(season)
    db.commit()
    return season


def _confidence(n: int, low: float | None, high: float | None) -> tuple[str, str]:
    if n == 0:
        return "empty", "Sem anotações encerradas ainda"
    if n < SMALL_SAMPLE or low is None or high is None:
        return "small", f"Pouca amostra: {n} de {SMALL_SAMPLE} para comparar"
    if low > 0:
        return "positive", "Acima da casa, além da margem de erro"
    if high < 0:
        return "negative", "Abaixo da casa, além da margem de erro"
    return "luck", "Ainda pode ser sorte"


Row = tuple[datetime, float, float | None, float | None, float | None, str, str, float | None]


def _breakdown(rows: list[Row], index: int, names: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Por mercado (index 5) ou por referência da odd (index 6): anotações, acertos, esperado pela casa e unidades."""
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        key = str(r[index])  # índices 5 e 6 são texto (mercado e referência da odd)
        b = out.setdefault(key, {"key": key, "label": (names or {}).get(key, key), "entries": 0, "wins": 0,
                                 "expected": 0.0, "units": 0.0})  # fmt: skip
        b["entries"] += 1
        b["wins"] += int(r[1] > 0)
        b["expected"] += r[3] or 0.0
        b["units"] += r[1]
    return sorted(
        ({**b, "expected": round(b["expected"], 1), "units": round(b["units"], 2)} for b in out.values()),
        key=lambda b: -b["entries"],
    )


def _measures(rows: list[Row]) -> dict[str, Any]:
    """Medições descritivas pedidas pelo usuário em 12/12/2026 (revisão dos analistas):

    - acerto necessário para empatar (média de 1/odd), ao lado do acerto e do que a casa previa;
    - CLV contra a foto de 1 h: a fração de odds que não se mexeram (CLV 0) e o CLV só das que se mexeram;
    - CLV contra a foto de ~5 min antes do apito (desde 12/12);
    - o resultado sem o melhor dia (lucro concentrado numa noite é variância, não método)."""
    odds = [r[2] for r in rows if r[2]]
    clvs = [r[4] for r in rows if r[4] is not None]
    moved = [c for c in clvs if abs(c) > 1e-9]
    clv5 = [r[7] for r in rows if r[7] is not None]
    by_day: dict[str, float] = {}
    for r in rows:
        day = r[0].astimezone(BRASILIA).date().isoformat()
        by_day[day] = by_day.get(day, 0.0) + r[1]
    best = max(by_day.items(), key=lambda kv: kv[1]) if len(by_day) > 1 else None
    return {
        "break_even": round(sum(1 / o for o in odds) / len(odds), 3) if odds else None,
        "clv_still_share": round(1 - len(moved) / len(clvs), 3) if clvs else None,
        "clv_moved": round(sum(moved) / len(moved), 4) if moved else None,
        "clv_moved_entries": len(moved),
        "clv5": round(sum(clv5) / len(clv5), 4) if clv5 else None,
        "clv5_entries": len(clv5),
        "best_day": {"day": best[0], "units": round(best[1], 2)} if best else None,
        "without_best_day": round(sum(r[1] for r in rows) - best[1], 2) if best else None,
    }


CLV_MIN = 30  # anotações com fechamento para o CLV valer como régua de consistência
BEAT_MIN = 50  # anotações decididas para o acerto contra a casa valer como régua (sem fechamento: múltiplas, ao vivo)
NEEDED_CAP = 5000


def _mean_ci(values: list[float]) -> tuple[float, float, float, float] | None:
    """Média, desvio padrão e faixa de 95% (aproximação normal)."""
    n = len(values)
    if n < 2:
        return None
    mean = sum(values) / n
    sd = math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1))
    half = 1.96 * sd / math.sqrt(n)
    return mean, sd, mean - half, mean + half


def _needed(mean: float, sd: float, n: int) -> int | None:
    """Quantas anotações a mais, no ritmo atual, para a faixa de 95% deixar de cruzar o zero (estimativa grosseira:
    supõe que a média e o desvio não mudam). None quando a média é zero ou o número passa do teto."""
    if abs(mean) < 1e-9 or sd <= 0:
        return None
    total = math.ceil((1.96 * sd / abs(mean)) ** 2)
    return max(0, total - n) if total <= NEEDED_CAP else None


def _consistency(rows: list[Row]) -> dict[str, Any]:
    """Medidor de consistência (pedido do usuário em 21/12/2026: "não contar só com sorte").

    O lucro oscila demais para mostrar vantagem em poucas centenas de anotações. Duas réguas oscilam menos:
    - **CLV** (pré-jogo): a odd anotada foi melhor que a do fechamento? Prefere o fechamento de ~5 min antes do apito
      (desde 12/12); sem ele, o de 1 h antes (onde muitas odds ficam paradas);
    - **acerto contra a casa** (sem fechamento: múltiplas e ao vivo): acertos a mais ou a menos do que as chances da
      casa sem margem previam, só nas anotações decididas (devolvidas ficam fora).

    Veredito só quando a faixa de 95% não cruza o zero. Descritivo: escolher depois o que passou exige pré-registro."""
    decided = [r for r in rows if abs(r[1]) > 1e-9 and r[3] is not None]
    beat: dict[str, Any] | None = None
    if decided:
        n = len(decided)
        wins = sum(1 for r in decided if r[1] > 0)
        expected = sum(float(r[3] or 0.0) for r in decided)
        var = sum(float(r[3] or 0.0) * (1 - float(r[3] or 0.0)) for r in decided)
        half = 1.96 * math.sqrt(var) / n if var > 0 else None
        excess = (wins - expected) / n
        beat = {
            "decided": n,
            "hit_rate": round(wins / n, 3),
            "implied": round(expected / n, 3),
            "excess": round(excess, 4),
            "ci": [round(excess - half, 4), round(excess + half, 4)] if half is not None else None,
            "needed": _needed(excess, math.sqrt(var / n), n) if var > 0 else None,
        }
    clv5 = [float(r[7]) for r in rows if r[7] is not None]
    clv1 = [float(r[4]) for r in rows if r[4] is not None]
    ref, values = ("5min", clv5) if len(clv5) >= CLV_MIN else ("1h", clv1)
    clv: dict[str, Any] | None = None
    stats = _mean_ci(values)
    if stats is not None:
        mean, sd, low, high = stats
        clv = {
            "reference": ref,
            "entries": len(values),
            "mean": round(mean, 4),
            "ci": [round(low, 4), round(high, 4)],
            "needed": _needed(mean, sd, len(values)),
        }

    def verdict(ci: list[float]) -> str:
        return "above" if ci[0] > 0 else ("below" if ci[1] < 0 else "undetermined")

    # Cada régua tem o seu veredito; o geral só aponta um lado quando nenhuma régua aponta o contrário.
    if clv is not None:
        clv["verdict"] = verdict(clv["ci"]) if clv["entries"] >= CLV_MIN else "small"
    if beat is not None:
        beat["verdict"] = verdict(beat["ci"]) if beat["decided"] >= BEAT_MIN and beat["ci"] is not None else "small"
    measured = {name: m["verdict"] for name, m in (("clv", clv), ("acerto", beat))
                if m is not None and m["verdict"] != "small"}  # fmt: skip
    codes = set(measured.values())
    if not measured:
        have = beat["decided"] if beat else 0
        code, label, basis = ("empty", "Sem anotações decididas", None) if not have else (
            "small", f"Pouca amostra: {have} de {BEAT_MIN} para medir", None)  # fmt: skip
    elif "above" in codes and "below" in codes:
        code, label, basis = "mixed", "As réguas discordam: ainda não dá para separar de sorte", "ambas"
    elif codes & {"above", "below"}:
        side = "above" if "above" in codes else "below"
        names = [k for k, v in measured.items() if v == side]
        basis = names[0] if len(names) == 1 else "ambas"
        what = {
            ("above", "clv"): "Preço melhor que o fechamento",
            ("above", "acerto"): "Acerta mais que a casa previa",
            ("below", "clv"): "Preço pior que o fechamento",
            ("below", "acerto"): "Acerta menos que a casa previa",
        }
        parts = [what[(side, k)] for k in names]
        label = " e ".join([parts[0], *(p[0].lower() + p[1:] for p in parts[1:])]) + ", além da margem de erro"
        code = side
    else:
        code, label, basis = "undetermined", "Ainda não dá para separar de sorte", None
    return {"consistency": code, "consistency_label": label, "consistency_basis": basis, "beat": beat,
            "clv_meter": clv}  # fmt: skip


def _summary(rows: list[Row]) -> dict[str, Any]:
    """rows: (quando, lucro em unidades, odd, chance da casa, CLV, mercado, casa da odd, CLV de ~5 min)."""
    rows = sorted(rows, key=lambda r: r[0])
    n = len(rows)
    profits = [r[1] for r in rows]
    total = sum(profits)
    mean = total / n if n else None
    sd = math.sqrt(sum((p - mean) ** 2 for p in profits) / (n - 1)) if n > 1 and mean is not None else None
    half = 1.96 * sd / math.sqrt(n) if sd is not None else None
    low, high = (mean - half, mean + half) if mean is not None and half is not None else (None, None)
    bank, peak, drawdown, curve = INITIAL, INITIAL, 0.0, []
    for when, profit, *_ in rows:
        bank += STAKE * profit
        peak = max(peak, bank)
        drawdown = max(drawdown, (peak - bank) / peak if peak else 0.0)
        curve.append([when.isoformat(), round(bank, 2)])
    clvs = [r[4] for r in rows if r[4] is not None]
    implied = [r[3] for r in rows if r[3] is not None]
    code, label = _confidence(n, low, high)
    from intellisports.services import alerts, prelive_journal  # tardia: o diário importa as linhas

    names = {
        r[5]: (alerts.TARGETS.get(r[5]) if r[6] == "ao vivo" else None) or prelive_journal.market_name(r[5])
        for r in rows
    }
    return {
        "expected_wins": round(sum(implied), 1) if implied else None,
        "profit_ci_units": [round(low * n, 1), round(high * n, 1)] if low is not None and high is not None else None,
        "target": TARGET,
        "by_market": _breakdown(rows, 5, names),
        "by_reference": _breakdown(rows, 6, {"pinnacle": "Pinnacle (referência afiada)"}),
        "entries": n,
        "wins": sum(1 for p in profits if p > 0),
        "losses": sum(1 for p in profits if p < 0),
        "hit_rate": round(sum(1 for p in profits if p > 0) / n, 3) if n else None,
        "implied": round(sum(implied) / len(implied), 3) if implied else None,
        "avg_odd": round(sum(r[2] for r in rows if r[2]) / max(1, sum(1 for r in rows if r[2])), 2) if n else None,
        "profit_units": round(total, 2),
        "bankroll": round(INITIAL + STAKE * total, 2),
        "roi": round(mean, 4) if mean is not None else None,
        "roi_ci": [round(low, 4), round(high, 4)] if low is not None and high is not None else None,
        "max_drawdown": round(drawdown, 4),
        "clv": round(sum(clvs) / len(clvs), 4) if clvs else None,
        "clv_entries": len(clvs),
        "confidence": code,
        "confidence_label": label,
        "curve": curve[-200:],
        **_measures(rows),
        **_consistency(rows),
    }


def seasons(db: Session) -> list[StrategySeason]:
    current_season(db)
    return list(db.scalars(select(StrategySeason).order_by(StrategySeason.id)))


def _journal_href(family: str) -> str:
    return f"/entradas?aba=todas&tipo=journal&familia={family}&periodo=tudo"


def _multiple_href() -> str:
    return "/entradas?aba=todas&tipo=multiple&periodo=tudo"


def _live_href() -> str:
    return "/diario"


def ranking(
    db: Session, user_id: uuid.UUID, now: datetime, season_id: int | None = None, all_time: bool = False
) -> dict[str, Any]:
    """Ranking de uma temporada (a atual, por padrão) ou do histórico completo (todas as temporadas somadas). Zerar
    nunca apaga entradas: cada temporada é só um intervalo de datas sobre o mesmo histórico."""
    listed = seasons(db)
    season = next((x for x in listed if x.id == season_id), None) or listed[-1]
    following = next((x for x in listed if x.id > season.id), None)
    start = datetime.min.replace(tzinfo=UTC) if all_time else as_utc(season.started_at)
    end = datetime.max.replace(tzinfo=UTC) if all_time or following is None else as_utc(following.started_at)
    groups: dict[str, dict[str, Any]] = {}

    def group(key: str, label: str, kind: str, family: str | None, href: str) -> dict[str, Any]:
        if key not in groups:
            groups[key] = {
                "key": key,
                "label": label,
                "kind": kind,
                "kind_label": ENTRY_KINDS[kind]["label"],
                "family": family,
                "family_label": FAMILIES.get(family or "", "Várias"),
                "href": href,
                "note": FAILED_NOTE if kind in ("journal", "multiple") and family in FAILED_IN_HISTORY else None,
                "rows": [],
            }
        return groups[key]

    active_rules = set(db.scalars(select(AlertRule.id).where(AlertRule.active.is_(True))))
    listing = entries.listing(db, user_id)["entries"]
    for e in listing:
        # Estudos pré-registrados ficam fora (o total deles só abre na regra de parada; ver o cabeçalho).
        if e["origin"] not in ("journal", "rule") or e["status"] != "settled" or e["profit"] is None:
            continue
        when = datetime.fromisoformat(e["decided_at"] or e["kickoff"])
        if not start <= when < end:
            continue
        if e["origin"] == "rule":
            # Regras ao vivo (21/12/2026, medidor de consistência): cada regra ativa é uma estratégia; as desligadas
            # ficam juntas. Sem fechamento ao vivo: a régua é o acerto contra a chance da casa no minuto.
            rule_id = e.get("rule_id")
            if rule_id in active_rules:
                g = group(f"rule:{rule_id}", f"Ao vivo · {e.get('study_name') or 'regra'}", "rule",
                          family_of(e["market"]), _live_href())  # fmt: skip
            else:
                g = group(RULES_OFF_KEY, "Ao vivo · regras desligadas (todas)", "rule", None, _live_href())
            g["rows"].append((when, float(e["profit"]), e.get("odd"), e.get("market_prob"), None,
                              e.get("market") or "", "ao vivo", None))  # fmt: skip
            continue
        fam = family_of(e["market"]) or "gols"
        if e.get("method") == "user_l10":  # o método do usuário: uma estratégia só, com o detalhe por mercado
            g = group(USER_METHOD_KEY, USER_METHOD_LABEL, "journal", None, _journal_href(""))
        else:
            g = group(f"journal:{fam}", f"Diário · {FAMILIES[fam]}", "journal", fam, _journal_href(fam))
        g["rows"].append((when, float(e["profit"]), e.get("odd"), e.get("market_prob"), e.get("clv"),
                          e.get("market") or "", e.get("book") or "", e.get("clv5")))  # fmt: skip

    for row in db.scalars(select(MultipleEntry).where(MultipleEntry.profit.is_not(None))):
        when = as_utc(row.decided_at)
        if not start <= when < end:
            continue
        fam = MULTIPLE_FAMILY.get(row.family, "gols")
        label = MULTIPLE_LABEL.get(row.family, FAMILIES[fam])
        g = group(f"multiple:{row.family}", f"Múltiplas · {label}", "multiple", fam, _multiple_href())
        g["rows"].append((when, float(row.profit or 0.0), row.odd, row.market_prob, None, "multiple", "múltipla", None))

    # Estratégias ainda sem entradas liquidadas também aparecem (com saldo inicial), para a disputa ficar completa.
    for fam in ("resultado", "gols", "escanteios", "cartoes"):
        group(f"journal:{fam}", f"Diário · {FAMILIES[fam]}", "journal", fam, _journal_href(fam))
    group(USER_METHOD_KEY, USER_METHOD_LABEL, "journal", None, _journal_href(""))
    for key, fam in MULTIPLE_FAMILY.items():
        label = MULTIPLE_LABEL.get(key, FAMILIES[fam])
        group(f"multiple:{key}", f"Múltiplas · {label}", "multiple", fam, _multiple_href())

    out = []
    for g in groups.values():
        rows = g.pop("rows")
        failed = (g["kind"] == "journal" and g["family"] in FAILED_IN_HISTORY) or (
            g["kind"] == "multiple" and g["key"].split(":", 1)[1] in PAUSED_MULTIPLES
        )
        off = g["key"] == RULES_OFF_KEY
        reason = "parado: modelo de gols reprovado" if failed else ("regras desligadas" if off else None)
        out.append({**g, **_summary(rows), "paused": failed or off, "paused_reason": reason})
    # Ordem fixa (nunca pelo saldo): ativas antes, depois o tipo e a família; liderar seria sorte com amostra pequena.
    out.sort(key=lambda s: (s["paused"], KIND_ORDER.get(s["kind"], 9), FAMILY_ORDER.get(s["family"] or "", 9),
                            s["label"]))  # fmt: skip
    return {
        "season": {
            "id": season.id,
            "started_at": as_utc(season.started_at).isoformat(),
            "ended_at": as_utc(following.started_at).isoformat() if following else None,
            "note": season.note,
            "current": following is None,
        },
        "all_time": all_time,
        "seasons": [{"id": x.id, "started_at": as_utc(x.started_at).isoformat(), "note": x.note} for x in listed],
        "initial": INITIAL,
        "stake": STAKE,
        "strategies": out,
    }
