"""Remove do banco os mercados com soma de probabilidades impossível (erro da fonte).

Uso (dentro do container da API):
    docker compose exec api-dev python scripts/clean_implausible_odds.py            # só lista
    docker compose exec api-dev python scripts/clean_implausible_odds.py --apply    # apaga

A regra é a mesma da importação (`odds_math.plausible_market`): numa casa real, as probabilidades implícitas de um
mercado completo somam entre 100% e 120% (na Betfair, entre 99,5% e 120%). A importação nova já descarta esses
mercados; este script limpa o que foi importado antes da regra (22/11/2026). A conta é feita no banco: são ~1 milhão
de odds. Os arquivos brutos continuam em backend/data/raw.
"""

import argparse
from collections import Counter

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from intellisports.config import get_settings
from intellisports.services.odds_math import (
    EXCHANGES,
    NOT_A_BOOKMAKER,
    PLAUSIBLE_OVERROUND,
    PLAUSIBLE_OVERROUND_EXCHANGE,
)

FIND = text(
    """
    SELECT match_id, source, bookmaker, market, line, phase, kickoff_utc, sum(1.0 / price) AS total
    FROM odds_quotes
    WHERE NOT (bookmaker = ANY(:skip))
    GROUP BY match_id, source, bookmaker, market, line, phase, kickoff_utc
    HAVING count(*) = CASE WHEN market = '1x2' THEN 3 ELSE 2 END
       AND (
         (bookmaker = ANY(:exchanges) AND (sum(1.0 / price) < :ex_low OR sum(1.0 / price) > :ex_high))
         OR (NOT (bookmaker = ANY(:exchanges)) AND (sum(1.0 / price) < :low OR sum(1.0 / price) > :high))
       )
    """
)
DELETE = text(
    """
    DELETE FROM odds_quotes
    WHERE match_id = :match_id AND source = :source AND bookmaker = :bookmaker AND market = :market
      AND line = :line AND phase = :phase AND kickoff_utc = :kickoff_utc
    """
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="apaga (sem isto, só lista)")
    args = parser.parse_args()
    with Session(create_engine(get_settings().database_url.get_secret_value())) as db:
        bad = db.execute(
            FIND,
            {
                "skip": list(NOT_A_BOOKMAKER),
                "exchanges": list(EXCHANGES),
                "low": PLAUSIBLE_OVERROUND[0],
                "high": PLAUSIBLE_OVERROUND[1],
                "ex_low": PLAUSIBLE_OVERROUND_EXCHANGE[0],
                "ex_high": PLAUSIBLE_OVERROUND_EXCHANGE[1],
            },
        ).all()
        summary = Counter((row.bookmaker, row.market, row.phase) for row in bad)
        print(f"{len(bad)} mercados implausíveis:")
        for (bookmaker, market, phase), count in summary.most_common():
            print(f"  {bookmaker} {market} {phase}: {count}")
        if args.apply and bad:
            for row in bad:
                db.execute(
                    DELETE,
                    {
                        "match_id": row.match_id,
                        "source": row.source,
                        "bookmaker": row.bookmaker,
                        "market": row.market,
                        "line": row.line,
                        "phase": row.phase,
                        "kickoff_utc": row.kickoff_utc,
                    },
                )
            db.commit()
            print("Apagados.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
