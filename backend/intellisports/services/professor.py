"""Professor: explicações didáticas em português de apostas no papel e resumo da semana (Fase 6).

O código calcula todos os números (probabilidade implícita, CLV, tamanho, resultado, ROI) e entrega ao Claude como
fatos; o Claude só explica. Ele não sugere apostas, não avalia se "vale a pena" apostar e sempre lembra que um
resultado isolado é variância. Cada texto é gerado uma vez e guardado (`professor_notes`): abrir de novo não gasta.
Uma aposta tem um texto enquanto está aberta e outro depois de liquidada.
"""

import json
import uuid
from datetime import datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.config import Settings
from intellisports.evaluation.trials import trial_count
from intellisports.models import Match, PaperBet, ProfessorNote, RiskEvent, Team, as_utc
from intellisports.services import llm, news, paper_betting, risk
from intellisports.services.leagues import LEAGUES

MARKETS = {"1x2": "1X2 (resultado final)", "ou": "mais/menos gols", "ah": "handicap asiático"}


class ProfessorText(BaseModel):
    title: str = Field(description="Título curto em português")
    text: str = Field(description="Explicação em português, 2 a 5 parágrafos curtos separados por linha em branco")


SYSTEM_PROMPT = """Você é o Professor de uma ferramenta pessoal de estudo do mercado de apostas em futebol, que usa \
só banca fictícia (apostas no papel). O leitor pode nunca ter apostado.

Explique em português do Brasil, com clareza e sem jargão sem explicação:
- use SOMENTE os fatos e números fornecidos; não calcule números novos nem invente dados;
- explique os termos que aparecerem (odd decimal, probabilidade implícita, margem, Kelly, CLV, variância);
- seja honesto: um resultado isolado é quase só variância; o CLV indica vantagem melhor que o lucro de poucas apostas;
- nunca recomende apostar, aumentar aposta ou "recuperar perdas"; não diga que algo é uma boa aposta para o futuro;
- quando fizer sentido, lembre que a maioria dos apostadores perde por causa da margem das casas;
- tom de professor paciente; parágrafos curtos; sem listas longas; sem emojis."""


class ProfessorError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _selection(bet: PaperBet, home: str, away: str) -> str:
    if bet.market == "ou":
        return f"{'mais' if bet.selection == 'over' else 'menos'} de {bet.line:g} gols"
    team = {"home": home, "away": away, "draw": "empate"}[bet.selection]
    if bet.market == "ah":
        return f"{team} com handicap {(bet.line if bet.selection == 'home' else -bet.line):+g}"
    return team


def bet_facts(db: Session, user_id: uuid.UUID, bet: PaperBet) -> dict[str, Any]:
    match = db.get(Match, bet.match_id)
    if match is None:
        raise ProfessorError("not_found", "Jogo não encontrado.")
    home = db.get(Team, match.home_team_id)
    away = db.get(Team, match.away_team_id)
    home_name, away_name = (home.name if home else "?"), (away.name if away else "?")
    facts: dict[str, Any] = {
        "jogo": f"{home_name} × {away_name}",
        "liga": LEAGUES[match.league].name if match.league in LEAGUES else match.league,
        "mercado": MARKETS[bet.market],
        "aposta": _selection(bet, home_name, away_name),
        "origem": "sinal de um modelo aprovado" if bet.origin == "signal" else "palpite manual do usuário",
        "odd": round(bet.odd, 2),
        "probabilidade_implicita": f"{1 / bet.odd:.1%}",
        "preco": "média das casas na foto de odds do momento do registro",
        "valor_apostado": risk.brl(bet.stake),
        "banca_antes": risk.brl(bet.balance_before),
        "fracao_da_banca": f"{bet.stake / bet.balance_before:.2%}" if bet.balance_before else None,
        "verificacoes_do_agente_de_risco": [c["detail"] for c in bet.risk_checks],
        "situacao": {"open": "aberta", "settled": "liquidada", "void": "devolvida"}[bet.status],
    }
    if bet.expected_profit is not None:
        facts["lucro_esperado_pelo_modelo"] = f"{bet.expected_profit:+.1%}"
    if bet.status != "open":
        facts["placar"] = f"{match.home_goals}–{match.away_goals}" if match.home_goals is not None else None
        facts["resultado"] = bet.outcome
        facts["lucro"] = risk.brl(bet.profit or 0.0)
    clv = paper_betting.closing_clv(db, bet, match)
    facts["clv_contra_fechamento"] = (
        {ref: f"{value:+.2%}" for ref, value in clv.items()} if clv else "ainda sem odd de fechamento importada"
    )
    notes = news.notes_for_matches(db, user_id, [match.id]).get(match.id, [])
    if notes:
        facts["noticias_do_jogo"] = [n.summary for n in notes[:6]]
    return facts


def _note(db: Session, user_id: uuid.UUID, kind: str, ref: str) -> ProfessorNote | None:
    return db.scalar(
        select(ProfessorNote).where(
            ProfessorNote.user_id == user_id, ProfessorNote.kind == kind, ProfessorNote.ref == ref
        )
    )


def _write(
    db: Session,
    app_settings: Settings,
    user_id: uuid.UUID,
    kind: str,
    ref: str,
    request: str,
    facts: dict[str, Any],
    now: datetime,
    client_factory: Any = None,
) -> ProfessorNote:
    existing = _note(db, user_id, kind, ref)
    if existing is not None:
        return existing
    settings = llm.get_settings(db, user_id)
    content = f"{request}\n\nFatos (JSON):\n{json.dumps(facts, ensure_ascii=False, sort_keys=True, indent=1)}"
    kwargs = {"client_factory": client_factory} if client_factory else {}
    result = llm.ask_json(
        db,
        app_settings,
        user_id,
        "professor",
        settings.professor_model,
        SYSTEM_PROMPT,
        content,
        ProfessorText,
        now,
        max_tokens=6000,
        effort="low",
        **kwargs,
    )
    note = ProfessorNote(
        user_id=user_id,
        kind=kind,
        ref=ref,
        created_at=now,
        model=result.model,
        text=f"{result.data.title.strip()}\n\n{result.data.text.strip()}",
        cost_usd=result.cost_usd,
    )
    db.add(note)
    db.commit()
    return note


def explain_bet(
    db: Session,
    app_settings: Settings,
    user_id: uuid.UUID,
    bet_id: uuid.UUID,
    now: datetime,
    client_factory: Any = None,
) -> ProfessorNote:
    bet = db.get(PaperBet, bet_id)
    if bet is None or bet.user_id != user_id:
        raise ProfessorError("not_found", "Aposta não encontrada.")
    facts = bet_facts(db, user_id, bet)
    request = (
        "Explique esta aposta no papel: o que significa a odd, como o tamanho foi decidido pelo Agente de Risco"
        + (", o que aconteceu e o que o resultado ensina (e o que não ensina)." if bet.status != "open" else ".")
        + " Se houver CLV, explique o que ele indica."
    )
    return _write(db, app_settings, user_id, "bet", f"{bet.id}:{bet.status}", request, facts, now, client_factory)


def week_label(now: datetime) -> str:
    year, week, _ = now.astimezone(risk.BRASILIA).isocalendar()
    return f"{year}-W{week:02d}"


def weekly_facts(db: Session, user_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    since = now - timedelta(days=7)
    bets = list(db.scalars(select(PaperBet).where(PaperBet.user_id == user_id)))
    settled = [b for b in bets if b.settled_at is not None and as_utc(b.settled_at) >= since]
    staked = sum(b.stake for b in settled if b.status == "settled")
    profit = sum(b.profit or 0.0 for b in settled)
    clv_values: dict[str, list[float]] = {}
    for bet in settled:
        match = db.get(Match, bet.match_id)
        if match is not None:
            for ref, value in paper_betting.closing_clv(db, bet, match).items():
                clv_values.setdefault(ref, []).append(value)
    bankroll = paper_betting.get_bankroll(db, user_id)
    events = list(db.scalars(select(RiskEvent).where(RiskEvent.user_id == user_id, RiskEvent.at >= since)))
    return {
        "semana": week_label(now),
        "banca_inicial": risk.brl(bankroll.initial),
        "saldo_atual": risk.brl(paper_betting.balance(db, bankroll)),
        "apostas_liquidadas_na_semana": len(settled),
        "acertos": sum(1 for b in settled if (b.profit or 0) > 0),
        "lucro_na_semana": risk.brl(profit),
        "roi_na_semana": f"{profit / staked:+.1%}" if staked else None,
        "clv_medio_na_semana": {ref: f"{sum(v) / len(v):+.2%} em {len(v)} apostas" for ref, v in clv_values.items()},
        "apostas_abertas": sum(1 for b in bets if b.status == "open"),
        "eventos_do_agente_de_risco": [e.detail for e in events[:10]],
        "tentativas_registradas_no_avaliador": trial_count(db, user_id),
        "componentes_aprovados": "nenhum (por isso não há sinais; só palpites manuais)",
    }


def weekly_summary(
    db: Session, app_settings: Settings, user_id: uuid.UUID, now: datetime, client_factory: Any = None
) -> ProfessorNote:
    facts = weekly_facts(db, user_id, now)
    request = (
        "Escreva o resumo da semana da banca fictícia: o que aconteceu, o que os números dizem e o que não dá para "
        "concluir com tão poucas apostas. Se não houve apostas, explique o que observar na próxima semana."
    )
    # Um texto por semana e por número de apostas liquidadas: aposta nova liquidada gera um resumo novo.
    ref = f"{facts['semana']}:{facts['apostas_liquidadas_na_semana']}"
    return _write(db, app_settings, user_id, "weekly", ref, request, facts, now, client_factory)
