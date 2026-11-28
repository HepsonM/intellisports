"""Bancas fictícias por estratégia e o ranking (ideia do usuário em 28/11/2026: "a disputa de qual regra é lucrativa").

Cada estratégia (cada estudo, o Diário de cada família de mercado, as Múltiplas de cada família) tem a sua banca de
R$ 1.000 fictícios, com aposta fixa de 1% da banca inicial (R$ 10) por entrada. O ranking é a soma das entradas já
liquidadas desde o início da temporada. "Zerar" abre uma temporada nova; as anteriores ficam guardadas.

Honestidade embutida:
- com cerca de 20 estratégias disputando, alguma sempre lidera por sorte no começo. Cada uma traz a margem de erro do
  ROI e um rótulo de confiança; liderar o ranking não gera sinal (isso continua exigindo o critério do estudo);
- os estudos aparecem com o saldo à mostra por decisão do usuário (anotada como desvio em cada estudo); o tamanho fixo
  e o critério de aprovação não mudam;
- as famílias reprovadas no teste histórico (gols e resultado, modelo 4) levam essa marca.
"""

import math
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.domain.markets import ENTRY_KINDS, FAMILIES, MULTIPLE_FAMILY, family_of
from intellisports.models import MultipleEntry, StrategySeason, as_utc
from intellisports.services import entries

INITIAL = 1000.0
STAKE = 10.0  # 1% da banca inicial, fixo: o saldo é a soma direta das entradas
SMALL_SAMPLE = 50
# Reprovados no teste histórico (modelo 4, 28/11/2026): os candidatos dessas famílias não têm valor provado.
FAILED_IN_HISTORY = {"gols", "resultado"}
FAILED_NOTE = "Reprovado no histórico: o modelo de gols e resultado perdeu para o mercado em 2018–2026 (CLV −5,2%)."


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
        return "empty", "sem entradas ainda"
    if n < SMALL_SAMPLE or low is None or high is None:
        return "small", f"amostra pequena ({n} de {SMALL_SAMPLE} para comparar)"
    if low > 0:
        return "positive", "positivo além da margem de erro"
    if high < 0:
        return "negative", "negativo além da margem de erro"
    return "luck", "ainda pode ser sorte (a margem de erro cruza o zero)"


def _summary(rows: list[tuple[datetime, float, float | None, float | None, float | None]]) -> dict[str, Any]:
    """rows: (quando, lucro em unidades, odd, chance da casa, CLV)."""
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
    return {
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
    }


def seasons(db: Session) -> list[StrategySeason]:
    current_season(db)
    return list(db.scalars(select(StrategySeason).order_by(StrategySeason.id)))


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

    listing = entries.listing(db, user_id)["entries"]
    for e in listing:
        if e["origin"] not in ("study", "journal") or e["status"] != "settled" or e["profit"] is None:
            continue
        if e["origin"] == "study" and e.get("descriptive"):
            continue  # mercado só descritivo dentro de um estudo (ex.: escanteios no estudo dos cartões)
        when = datetime.fromisoformat(e["decided_at"] or e["kickoff"])
        if not start <= when < end:
            continue
        family = family_of(e["market"])
        if e["origin"] == "study":
            g = group(
                f"study:{e['study_key']}", e["study_name"] or e["study_key"], "study", family,
                f"/entradas?origem=study&estudo={e['study_key']}&periodo=tudo",
            )  # fmt: skip
            if g["family"] != family:
                g["family"], g["family_label"] = None, "Várias"
        else:
            fam = family or "gols"
            g = group(
                f"journal:{fam}", f"Diário · {FAMILIES[fam]}", "journal", fam,
                "/entradas?origem=journal&periodo=tudo",
            )  # fmt: skip
        g["rows"].append((when, float(e["profit"]), e.get("odd"), e.get("market_prob"), e.get("clv")))

    for row in db.scalars(select(MultipleEntry).where(MultipleEntry.profit.is_not(None))):
        when = as_utc(row.decided_at)
        if not start <= when < end:
            continue
        fam = MULTIPLE_FAMILY.get(row.family, "gols")
        g = group(f"multiple:{row.family}", f"Múltiplas · {FAMILIES[fam]}", "multiple", fam, "/multiplas")
        g["rows"].append((when, float(row.profit or 0.0), row.odd, row.market_prob, None))

    # Estratégias ainda sem entradas liquidadas também aparecem (com saldo inicial), para a disputa ficar completa.
    for fam in ("resultado", "gols", "escanteios", "cartoes"):
        group(f"journal:{fam}", f"Diário · {FAMILIES[fam]}", "journal", fam, "/entradas?origem=journal&periodo=tudo")
    for key, fam in MULTIPLE_FAMILY.items():
        group(f"multiple:{key}", f"Múltiplas · {FAMILIES[fam]}", "multiple", fam, "/multiplas")

    out = []
    for g in groups.values():
        rows = g.pop("rows")
        out.append({**g, **_summary(rows)})
    out.sort(key=lambda s: (-(s["entries"] > 0), -s["bankroll"], -s["entries"]))
    for position, s in enumerate(out, start=1):
        s["position"] = position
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
