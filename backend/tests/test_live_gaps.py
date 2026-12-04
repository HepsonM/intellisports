"""Buracos na coleta ao vivo (03/12/2026): detectados só com a bola rolando, marcados nos períodos e nos lances, sem
mudar o índice de pressão dos protocolos."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from intellisports.services import live_insights

T0 = datetime(2026, 12, 3, 20, 0, tzinfo=UTC)


def _snap(minute, status="1H", corners=(0, 0)):
    return SimpleNamespace(
        minute=minute,
        status=status,
        captured_at=T0 + timedelta(minutes=minute),
        stats={"home": {"corners": corners[0]}, "away": {"corners": corners[1]}},
        extra=None,
    )


def test_gaps_only_count_minutes_with_the_ball_rolling():
    snaps = [_snap(m) for m in range(1, 15)] + [_snap(45, "HT"), _snap(46, "2H"), _snap(47, "2H"), _snap(88, "2H")]
    # 14' → 45' (intervalo): a foto do intervalo não conta; 47' → 88' é buraco
    assert live_insights.gaps(snaps) == [(47, 88)]
    assert live_insights.gap_minutes([(14, 88)]) == 73
    assert live_insights.gaps([_snap(m) for m in range(1, 30)]) == []
    # 3 minutos sem foto é atraso normal da fonte, não buraco
    assert live_insights.gaps([_snap(10), _snap(13)]) == []


def test_corners_after_a_gap_are_flagged_and_periods_marked_incomplete():
    snaps = [_snap(m) for m in range(1, 15)] + [_snap(88, "2H", corners=(5, 1))]
    acts = live_insights.actions(snaps)
    assert [(a.minute, a.side, a.count) for a in acts if a.kind == "corner"] == [(88, "home", 5), (88, "away", 1)]
    found = live_insights.gaps(snaps)
    assert {b for _, b in found} == {88}  # a API marca esses lances como "depois de um trecho sem fotos"
    windows = {w["key"]: w for w in live_insights.windows(snaps, [])}
    assert windows["all"]["incomplete"] and windows["last15"]["incomplete"]
    clean = {w["key"]: w for w in live_insights.windows([_snap(m) for m in range(1, 30)], [])}
    assert not clean["all"]["incomplete"]
