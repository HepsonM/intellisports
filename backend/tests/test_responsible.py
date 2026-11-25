"""Pausa voluntária: só pode ser criada ou estendida."""

from datetime import UTC, datetime, timedelta

import pytest

from intellisports.services.responsible import PauseError, extend_pause, is_paused

NOW = datetime(2026, 11, 21, 12, tzinfo=UTC)


def test_new_pause():
    assert extend_pause(None, 7, NOW) == NOW + timedelta(days=7)


def test_pause_cannot_be_shortened():
    current = NOW + timedelta(days=30)
    assert extend_pause(current, 1, NOW) == current


def test_pause_can_be_extended():
    assert extend_pause(NOW + timedelta(days=2), 10, NOW) == NOW + timedelta(days=10)


@pytest.mark.parametrize("days", [0, -1, 366])
def test_invalid_days(days):
    with pytest.raises(PauseError):
        extend_pause(None, days, NOW)


def test_is_paused():
    assert is_paused(NOW + timedelta(seconds=1), NOW)
    assert not is_paused(NOW - timedelta(seconds=1), NOW)
    assert not is_paused(None, NOW)


def test_pause_api(client, auth_headers):
    assert client.get("/api/responsible/pause", headers=auth_headers).json()["paused"] is False
    response = client.post("/api/responsible/pause", headers=auth_headers, json={"days": 3})
    assert response.status_code == 200 and response.json()["paused"] is True
    first_end = response.json()["paused_until"]
    shorter = client.post("/api/responsible/pause", headers=auth_headers, json={"days": 1}).json()
    assert shorter["paused_until"] == first_end


def test_pause_api_has_no_cancel_route(client, auth_headers):
    assert client.delete("/api/responsible/pause", headers=auth_headers).status_code == 405


def test_pause_api_invalid(client, auth_headers):
    response = client.post("/api/responsible/pause", headers=auth_headers, json={"days": 0})
    assert response.status_code == 422 and response.json()["detail"]["code"] == "invalid_pause"
