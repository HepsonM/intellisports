"""Plano da API-Football: leitura do /status, vencimento e aviso no painel."""

from datetime import UTC, datetime

from intellisports.models import SourceQuota
from intellisports.services import api_football
from intellisports.services.http import HttpResponse

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
BODY = {
    "response": {
        "account": {"email": "nao-sai-daqui@exemplo.com"},
        "subscription": {"plan": "Pro", "end": "2026-12-25T21:31:33+00:00", "active": True},
        "requests": {"current": 120, "limit_day": 7500},
    }
}


def test_parse_plan_keeps_only_plan_end_and_limit():
    plan, end, limit = api_football.parse_plan(BODY)
    assert (plan, end, limit) == ("Pro", datetime(2026, 12, 25, tzinfo=UTC), 7500)
    assert api_football.parse_plan({}) == (None, None, None)


def test_refresh_and_warning_window(session_factory):
    with session_factory() as db:
        detail = api_football.refresh_plan(db, "chave", NOW, lambda url, headers=None: HttpResponse(200, BODY, {}))
        assert "25/12/2026" in detail and "10 dias" in detail
        row = db.get(SourceQuota, api_football.SOURCE)
        row.updated_at = NOW  # resposta recente: o plano pago vale
        db.commit()
        view = api_football.plan_view(db, NOW)
        assert view["days_left"] == 10 and view["paid"] is True and view["warn"] is True
        assert api_football.plan_view(db, datetime(2026, 12, 1, tzinfo=UTC))["warn"] is False  # 24 dias: sem aviso


def test_refresh_replaces_stale_quota_after_renewal(session_factory):
    """Renovou no meio do dia: o saldo de 79 do plano grátis não pode travar as chamadas até a meia-noite UTC."""
    with session_factory() as db:
        db.merge(SourceQuota(source=api_football.SOURCE, remaining=79, limit_day=100, updated_at=NOW))
        db.commit()
        api_football.refresh_plan(db, "chave", NOW, lambda url, headers=None: HttpResponse(200, BODY, {}))
        assert api_football.quota_left(db, NOW) == 7500 - 120
        assert api_football.paid_plan(db, NOW) is True
