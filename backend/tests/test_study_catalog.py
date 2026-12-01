"""Textos de leigo dos estudos e a lista do que já foi testado (redesenho de Estudos, 30/11/2026)."""

from intellisports.services import study_catalog


def test_enrich_gives_phase_status_and_plain_question():
    item = {"key": "goal_signal", "name": "x", "unit": "jogos de ajuste", "ready": False, "late": False}
    out = study_catalog.enrich(item)
    assert out["status"] == "fitting" and out["status_label"] == "Ajustando o modelo"
    assert out["question_plain"].endswith("?") and out["judged_by_plain"]
    assert out["detail_href"] == "/estudos/estudo?k=goal_signal"
    late = study_catalog.enrich({**item, "unit": "entradas", "late": True})
    assert late["status"] == "late"
    assert study_catalog.enrich({**item, "ready": True})["status"] == "ready"


def test_every_known_test_has_a_lesson():
    for name in ("Modelo 1: Elo", "Estratégia 4: casa lenta", "Controle 2: sempre no favorito", "Modelo 5: gols"):
        assert study_catalog.lesson(name)
    assert study_catalog.lesson("Algo novo") is None
