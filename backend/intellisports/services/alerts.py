"""Motor de alertas ao vivo (Fase 7): regras do usuário avaliadas a cada foto do jogo.

Exemplo: "minuto 60–80, empate, pressão do mandante acima de 60 por 6 minutos, com pelo menos 1 finalização no gol
e 2 escanteios dele nos últimos 10 minutos → avisar", com período de silêncio entre avisos.

Pela regra 7, **toda regra registrada soma no N de tentativas**: inventar regras olhando jogos é uma forma de
tentar até achar algo. O alerta é um aviso para olhar o jogo; não registra aposta nem passa pelo Agente de Risco.

Condições do **time em foco** (o que está pressionando): pressão sustentada, chutes no gol, chutes, escanteios e xG
nos últimos 10 minutos, posse nos últimos 5, cartão vermelho e Forte Pressão.

Cada regra declara o **mercado-alvo** (próximo gol do time em foco, ou mais gols na linha principal). No disparo, o
alerta grava a odd ao vivo daquele minuto (API-Football, provável bet365, só estudo) e a chance do mercado sem margem.
O resultado de cada regra mostra acertos, odd média, chance que o mercado dava e o ROI que teria tido apostando 1
unidade por alerta, sempre com o tamanho da amostra. Sem histórico minuto a minuto, não há backtest antigo.
"""

import logging
import re
import unicodedata
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from intellisports.domain import markets as market_families
from intellisports.evaluation import settlement
from intellisports.models import (
    AlertBlock,
    AlertEvent,
    AlertRule,
    LiveEvent,
    LiveOdds,
    LivePlayer,
    LiveSnapshot,
    Match,
    PrematchOdds,
    Team,
    as_utc,
)
from intellisports.services import live_insights, live_model, notifications, odds_math, pressure

logger = logging.getLogger("intellisports.alerts")

FOLLOW_UP_MINUTES = 15
WINDOW = 10
MARKET_MAX_AGE = timedelta(minutes=3)  # odd ao vivo mais velha que isso não vale para o alerta
TARGETS = {
    "next_goal_side": "Próximo gol do time em foco",
    "over_main": "Mais gols na linha principal",
    "next_corner_side": "Próximo escanteio do time em foco",
    "corners_over_main": "Mais escanteios na linha asiática",
    "cards_over_main": "Mais cartões na linha",
    "goals_limit_ft": "Over limite: mais um gol até o fim",
    "goals_limit_ht": "Over limite HT: mais um gol até o intervalo",
    "corners_limit_ft": "Escanteio limite: mais um escanteio até o fim",
    "corners_limit_ht": "Escanteio limite HT: mais um escanteio até o intervalo",
    "corners_asian_next": "Cantos asiáticos: linha total + 1 até o fim",
    "corners_asian_ht": "Cantos asiáticos HT: linha total + 1 até o intervalo",
    "corners_asian_main": "Cantos asiáticos: linha principal da casa até o fim",
    "corners_asian_main_ht": "Cantos asiáticos HT: linha principal da casa até o intervalo",
    "corner_race": "Corrida aos N escanteios: time em foco chega primeiro",
}
HT_TARGETS = ("goals_limit_ht", "corners_limit_ht", "corners_asian_ht", "corners_asian_main_ht")
# Asiático de escanteios na linha principal da casa, qualquer que seja (19/12/2026: no fim do jogo ela costuma ser
# total + 1,5; no 1º tempo, total + 1). Só entra com a linha acima do total do momento.
ASIAN_MAIN_TARGETS = ("corners_asian_main", "corners_asian_main_ht")
# Cenários de placar (06/12/2026): basta um deles. "favorite_behind_by_1": o favorito das odds pré-jogo perde por 1;
# "leader_down_by_1": diferença de 1 gol e o time que está ganhando tem mais expulsões que o outro.
Scenario = Literal["level", "favorite_behind_by_1", "leader_down_by_1"]
# Mercados "limite": a linha é o total do momento + 0,5 (basta mais um evento).
LIMIT_TARGETS = ("goals_limit_ft", "goals_limit_ht", "corners_limit_ft", "corners_limit_ht")
SIDE_TARGETS = ("next_goal_side", "next_corner_side", "corner_race")


class RuleConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    minute_from: int = Field(default=0, ge=0, le=120)
    minute_to: int = Field(default=95, ge=0, le=125)
    score_state: Literal["any", "level", "home_ahead", "away_ahead", "not_level"] = "any"
    max_total_goals: int | None = Field(default=None, ge=0, le=15)
    # favorite: o favorito das odds pré-jogo (corrida aos 7 escanteios, 19/12/2026).
    pressure_side: Literal["none", "home", "away", "either", "losing", "favorite"] = "either"
    pressure_min: float = Field(default=60.0, ge=0, le=100)
    pressure_minutes: int = Field(default=5, ge=1, le=30)
    min_shots_on_10: int = Field(default=0, ge=0, le=20)  # do time pressionando, nos últimos 10 minutos
    min_corners_10: int = Field(default=0, ge=0, le=20)
    min_shots_10: int = Field(default=0, ge=0, le=30)
    min_xg_10: float = Field(default=0.0, ge=0, le=5)
    min_possession_5: float = Field(default=0.0, ge=0, le=100)  # posse do time em foco nos últimos 5 minutos, %
    # focus_not_down: não dispara quando o time em foco tem mais expulsões que o adversário (19/12/2026).
    red_card: Literal["any", "opponent_down", "no_red", "focus_not_down"] = "any"
    require_strong_pressure: bool = False
    # Jogo todo (os dois times): faltas nos últimos 10 minutos e cartões já mostrados (amarelos + vermelhos).
    min_fouls_10: int = Field(default=0, ge=0, le=40)
    min_cards: int = Field(default=0, ge=0, le=20)
    max_cards: int | None = Field(default=None, ge=0, le=20)
    target: Literal[
        "next_goal_side",
        "over_main",
        "next_corner_side",
        "corners_over_main",
        "cards_over_main",
        "goals_limit_ft",
        "goals_limit_ht",
        "corners_limit_ft",
        "corners_limit_ht",
        "corners_asian_next",
        "corners_asian_ht",
        "corners_asian_main",
        "corners_asian_main_ht",
        "corner_race",
    ] = "next_goal_side"
    scenarios: list[Scenario] = Field(default_factory=list)  # vazio: qualquer placar
    # Acumulado do jogo até o minuto, do time em foco (o "funil" do usuário, 06/12/2026).
    min_shots_on_total: int = Field(default=0, ge=0, le=40)
    min_possession_total: float = Field(default=0.0, ge=0, le=100)
    # "Jogo aberto" (27/12/2026): posse do time em foco no jogo no máximo X% e time em foco que não é o favorito das
    # odds pré-jogo (sem favorito conhecido, não entra).
    max_possession_total: float | None = Field(default=None, ge=0, le=100)
    focus_not_favorite: bool = False
    # APPM próprio do time em foco (live_insights.danger por minuto): no jogo e nos últimos 10 minutos.
    min_appm_total: float = Field(default=0.0, ge=0, le=5)
    min_appm_10: float = Field(default=0.0, ge=0, le=5)
    # "Equação de CG" do método funil (13/12/2026): chutes + escanteios não sequenciais do time em foco, no jogo.
    min_cg_total: int = Field(default=0, ge=0, le=80)
    # APPM v2 (comparação com o CornerPro, 18/12/2026): (todos os chutes + chutes no gol) do time em foco por minuto.
    min_shot_rate_total: float = Field(default=0.0, ge=0, le=5)
    # Hack v2 (pedido do usuário, 19/12/2026): placar visto do time em foco (empate ou ele perdendo por 1) e atividade
    # recente com "ou": N+ chutes no gol OU APPM próprio X+ nos últimos 10 min (basta um dos dois).
    # level_or_behind (19/12/2026): empatando ou perdendo por qualquer diferença.
    # behind (28/12/2026): perdendo por qualquer diferença (favorito perdendo no fim, escanteios).
    # ahead (28/12/2026): ganhando por qualquer diferença (quem pressiona já ganhando no fim, gols).
    focus_score: Literal["level_or_behind_1", "level_or_behind", "behind", "ahead"] | None = None
    recent_shots_on_or: int = Field(default=0, ge=0, le=20)
    recent_appm_or: float = Field(default=0.0, ge=0, le=5)
    # Escanteios do time em foco nos últimos 5 minutos (regras de escanteio do Hack v2, pedido do usuário, 19/12/2026).
    min_corners_5: int = Field(default=0, ge=0, le=10)
    # Chutes do time em foco nos últimos 5 min (qualquer chute; pedido do usuário, 20/12/2026).
    min_shots_5: int = Field(default=0, ge=0, le=15)
    # Chutes + escanteios do time em foco nos últimos 10 min ("sinal de vida"; regra 101, 30/12/2026).
    min_activity_10: int = Field(default=0, ge=0, le=20)
    race_n: int = Field(default=5, ge=2, le=15)  # corrida: a quantos escanteios
    # Jogo todo: escanteios já batidos (somando os dois times) e diferença máxima de gols no placar.
    min_total_corners: int = Field(default=0, ge=0, le=30)
    max_total_corners: int | None = Field(default=None, ge=0, le=30)
    max_goal_diff: int | None = Field(default=None, ge=0, le=10)
    # Aborto do funil combado (pedido do usuário, 17/12/2026): gol entre esses minutos cancela a entrada.
    no_goal_from: int | None = Field(default=None, ge=0, le=120)
    no_goal_to: int | None = Field(default=None, ge=0, le=125)
    cooldown_minutes: int = Field(default=15, ge=1, le=120)
    # Odd mínima do mercado-alvo (pedido do usuário, 08/12/2026): abaixo dela a regra não entra e espera, dentro da
    # janela, o minuto em que a odd chega lá (no "limite", a odd sobe enquanto o evento não sai).
    min_odd: float | None = Field(default=None, ge=1.01, le=20)
    # Odd máxima (corrida aos N escanteios, 19/12/2026): acima dela a regra também espera, dentro da janela.
    max_odd: float | None = Field(default=None, ge=1.01, le=50)
    # Escanteios do time em foco menos os do adversário no intervalo (só no 2º tempo; 19/12/2026).
    min_corner_lead_ht: int = Field(default=0, ge=0, le=15)
    # Pico de pressão do time em foco no 1º tempo (só no 2º tempo; 19/12/2026).
    min_peak_pressure_ht: float = Field(default=0.0, ge=0, le=100)
    # Cantos asiáticos (linha principal): no máximo quantos escanteios acima do total da casa a linha pode estar
    # (pedido do usuário, 20/12/2026). Com 1: entra no limite (total + 0,5) ou no asiático inteiro (total + 1) e espera,
    # dentro da janela, enquanto a casa oferece uma linha mais alta (ex.: 8,5 com 7 escanteios pede 2 a mais).
    max_line_ahead: float | None = Field(default=None, ge=0.5, le=5)

    @model_validator(mode="after")
    def _check(self) -> "RuleConfig":
        if self.minute_from > self.minute_to:
            raise ValueError("O minuto inicial precisa ser menor que o final.")
        if self.pressure_side == "none" and self.target in SIDE_TARGETS:
            # Sem time em foco não há "próximo gol (ou escanteio) dele": vale o mercado de linha (também nas regras
            # antigas, que não tinham mercado-alvo e continuam disparando do mesmo jeito).
            self.target = (
                "over_main"
                if self.target == "next_goal_side"
                else "corners_over_main"
                if self.target == "next_corner_side"
                else "corners_limit_ft"
            )
        if self.min_odd is not None and self.max_odd is not None and self.min_odd > self.max_odd:
            raise ValueError("A odd mínima precisa ser menor que a máxima.")
        if self.target in HT_TARGETS and self.minute_from > 45:
            raise ValueError("Mercado do 1º tempo: a janela precisa começar antes dos 45 minutos.")
        return self


_SCORE_TEXT = {
    "level": "jogo empatado",
    "home_ahead": "mandante na frente",
    "away_ahead": "visitante na frente",
    "not_level": "alguém na frente",
}
_SCENARIO_TEXT = {
    "level": "empate",
    "favorite_behind_by_1": "favorito (pelas odds pré-jogo) perdendo por 1",
    "leader_down_by_1": "quem ganha por 1 está com um a menos",
}
_FOCUS_TEXT = {
    "home": "o mandante",
    "away": "o visitante",
    "either": "o time que cumprir as condições",
    "losing": "o time que está perdendo",
    "favorite": "o favorito pelas odds pré-jogo",
}
_RED_TEXT = {
    "opponent_down": "o adversário do time em foco está com um a menos",
    "no_red": "ninguém foi expulso",
    "focus_not_down": "o time em foco não está com um a menos (sem expulsão, ou expulsão só do adversário)",
}


def _num(value: float) -> str:
    return f"{value:g}".replace(".", ",")


def explain(c: RuleConfig) -> list[str]:
    """Todas as condições da regra em português, na ordem em que o motor confere (tela de regras, "Ver detalhes")."""
    out = [f"Janela: do minuto {c.minute_from} ao {c.minute_to}."]
    if c.score_state != "any":
        out.append(f"Placar: {_SCORE_TEXT[c.score_state]}.")
    if c.scenarios:
        out.append("Placar: " + " ou ".join(_SCENARIO_TEXT[s] for s in c.scenarios) + ".")
    if c.max_total_goals is not None:
        out.append(f"No máximo {c.max_total_goals} gol(s) no placar.")
    if c.max_goal_diff is not None:
        out.append(f"Diferença de no máximo {c.max_goal_diff} gol(s).")
    if c.no_goal_from is not None and c.no_goal_to is not None:
        out.append(f"Aborta se sair gol entre {c.no_goal_from}' e {c.no_goal_to}'.")
    if c.pressure_side == "none":
        out.append("Sem time em foco: olha o jogo todo.")
    else:
        focus = f"Time em foco: {_FOCUS_TEXT[c.pressure_side]}"
        if c.pressure_min > 0:
            focus += f", com pressão {_num(c.pressure_min)}+ por {c.pressure_minutes} min"
        out.append(focus + ".")
    team = [
        (c.min_possession_total, "posse no jogo {}%+"),
        (c.max_possession_total or 0, "posse no jogo de até {}%"),
        (c.min_shots_on_total, "{}+ chutes no gol no jogo"),
        (c.min_cg_total, "CG (chutes + escanteios não seguidos) {}+ no jogo"),
        (c.min_appm_total, "APPM próprio {}+ no jogo"),
        (c.min_appm_10, "APPM próprio {}+ nos últimos 10 min"),
        (c.min_shot_rate_total, "chutes por minuto {}+ no jogo"),
        (c.min_shots_on_10, "{}+ chutes no gol nos últimos 10 min"),
        (c.min_shots_10, "{}+ chutes nos últimos 10 min"),
        (c.min_corners_10, "{}+ escanteios nos últimos 10 min"),
        (c.min_corners_5, "{}+ escanteios nos últimos 5 min"),
        (c.min_shots_5, "{}+ chutes nos últimos 5 min"),
        (c.min_activity_10, "{}+ chutes ou escanteios nos últimos 10 min"),
        (c.min_xg_10, "xG {}+ nos últimos 10 min"),
        (c.min_possession_5, "posse {}%+ nos últimos 5 min"),
    ]
    parts = [text.format(_num(value)) for value, text in team if value]
    if c.min_corner_lead_ht:
        parts.append(f"{c.min_corner_lead_ht}+ escanteios a mais que o adversário no intervalo")
    if c.min_peak_pressure_ht:
        parts.append(f"pico de pressão {_num(c.min_peak_pressure_ht)}+ no 1º tempo")
    if c.focus_not_favorite:
        parts.append("não é o favorito pelas odds pré-jogo")
    if c.focus_score == "level_or_behind":
        parts.insert(0, "empatando ou perdendo (nunca ganhando)")
    if c.focus_score == "level_or_behind_1":
        parts.insert(0, "empatando ou perdendo por 1 (nunca ganhando nem perdendo por 2+)")
    if c.focus_score == "behind":
        parts.insert(0, "perdendo (por qualquer diferença)")
    if c.focus_score == "ahead":
        parts.insert(0, "ganhando (por qualquer diferença)")
    recent = []
    if c.recent_shots_on_or:
        recent.append(f"{c.recent_shots_on_or}+ chutes no gol")
    if c.recent_appm_or:
        recent.append(f"APPM próprio {_num(c.recent_appm_or)}+")
    if recent:
        parts.append(" ou ".join(recent) + " nos últimos 10 min")
    if parts:
        out.append("Do time em foco: " + "; ".join(parts) + ".")
    if c.require_strong_pressure:
        out.append("Com o selo Forte Pressão.")
    if c.red_card != "any":
        out.append(f"Expulsão: {_RED_TEXT[c.red_card]}.")
    game = []
    if c.min_fouls_10:
        game.append(f"{c.min_fouls_10}+ faltas nos últimos 10 min")
    if c.min_cards:
        game.append(f"{c.min_cards}+ cartões")
    if c.max_cards is not None:
        game.append(f"no máximo {c.max_cards} cartões")
    if c.min_total_corners:
        game.append(f"{c.min_total_corners}+ escanteios")
    if c.max_total_corners is not None:
        game.append(f"no máximo {c.max_total_corners} escanteios")
    if game:
        out.append("No jogo (os dois times): " + "; ".join(game) + ".")
    market = f"Entrada: {TARGETS[c.target]}"
    if c.target == "corner_race":
        market += f" (a {c.race_n} escanteios)"
    if c.min_odd is not None and c.max_odd is not None:
        market += f", com odd entre {_num(c.min_odd)} e {_num(c.max_odd)} (fora disso espera, dentro da janela)"
    elif c.min_odd is not None:
        market += f", com odd {_num(c.min_odd)} ou mais (abaixo disso espera, dentro da janela)"
    elif c.max_odd is not None:
        market += f", com odd até {_num(c.max_odd)} (acima disso espera, dentro da janela)"
    if c.max_line_ahead is not None and c.target in ASIAN_MAIN_TARGETS:
        market += (
            f"; só com a linha até {_num(c.max_line_ahead)} escanteio(s) acima do total da casa (limite ou asiático; "
            "linha mais alta espera, dentro da janela)"
        )
    out.append(market + ". Uma entrada de 1 unidade, à odd do minuto.")
    out.append(f"Depois de disparar, espera {c.cooldown_minutes} min para disparar de novo no mesmo jogo.")
    return out


# Regras-modelo, pedidas pelo usuário em 25/11/2026, a partir de leituras comuns de analistas de ao vivo. **Nenhuma
# foi testada**: cada uma, ao ser registrada, soma 1 no N como qualquer regra (regra 7), e o resultado dela contra o
# mercado ao vivo é o que diz se a leitura vale algo.
UNTESTED = "Leitura comum entre analistas de ao vivo, ainda não testada. "
DEFAULT_RULES: list[dict[str, object]] = [
    {
        "name": "Modelo · Gol: pressão no empate (60–80')",
        "hypothesis": UNTESTED + "No empate da reta final, o time que pressiona em bloco, com chutes no gol e chances "
        "de qualidade (xG), marca o próximo gol mais vezes do que a odd ao vivo indica.",
        "config": {
            "minute_from": 60,
            "minute_to": 80,
            "score_state": "level",
            "pressure_side": "either",
            "pressure_min": 50,
            "pressure_minutes": 5,
            "min_shots_on_10": 2,
            "min_xg_10": 0.25,
            "target": "next_goal_side",
            "cooldown_minutes": 15,
        },
    },
    {
        "name": "Modelo · Gol: quem está perdendo vai para cima (65–88')",
        "hypothesis": UNTESTED + "O time que está perdendo e pressiona com chutes no gol na reta final marca o próximo "
        "gol mais vezes do que o mercado espera (o adversário recua para segurar).",
        "config": {
            "minute_from": 65,
            "minute_to": 88,
            "score_state": "not_level",
            "pressure_side": "losing",
            "pressure_min": 45,
            "pressure_minutes": 5,
            "min_shots_on_10": 2,
            "target": "next_goal_side",
            "cooldown_minutes": 15,
        },
    },
    {
        "name": "Modelo · Gol no 1º tempo do 0 × 0 (25–40')",
        "hypothesis": UNTESTED + "Num 0 × 0 com pressão e chances claras (xG) entre os minutos 25 e 40, o mercado "
        "subestima a chance de sair gol: a linha de gols está baixa demais.",
        "config": {
            "minute_from": 25,
            "minute_to": 40,
            "score_state": "level",
            "max_total_goals": 0,
            "pressure_side": "either",
            "pressure_min": 40,
            "pressure_minutes": 4,
            "min_xg_10": 0.3,
            "target": "over_main",
            "cooldown_minutes": 20,
        },
    },
    {
        "name": "Modelo · Gol: superioridade numérica (30–85')",
        "hypothesis": UNTESTED + "Com um jogador a mais e já pressionando, o time marca o próximo gol mais vezes do "
        "que a odd ao vivo indica.",
        "config": {
            "minute_from": 30,
            "minute_to": 85,
            "pressure_side": "either",
            "pressure_min": 35,
            "pressure_minutes": 3,
            "min_shots_on_10": 1,
            "red_card": "opponent_down",
            "target": "next_goal_side",
            "cooldown_minutes": 20,
        },
    },
    {
        "name": "Modelo · Escanteio: pressão com escanteios recentes (20–85')",
        "hypothesis": UNTESTED + "O time que pressiona e já forçou escanteios nos últimos 10 minutos ganha o próximo "
        "escanteio mais vezes do que a odd ao vivo indica.",
        "config": {
            "minute_from": 20,
            "minute_to": 85,
            "pressure_side": "either",
            "pressure_min": 40,
            "pressure_minutes": 5,
            "min_corners_10": 2,
            "target": "next_corner_side",
            "cooldown_minutes": 10,
        },
    },
    {
        "name": "Modelo · Escanteios: time perdendo no fim (70–88')",
        "hypothesis": UNTESTED + "Quando quem está perdendo pressiona no fim, saem mais escanteios do que a linha "
        "asiática de escanteios prevê (cruzamentos e bolas bloqueadas).",
        "config": {
            "minute_from": 70,
            "minute_to": 88,
            "score_state": "not_level",
            "pressure_side": "losing",
            "pressure_min": 35,
            "pressure_minutes": 4,
            "min_corners_10": 1,
            "target": "corners_over_main",
            "cooldown_minutes": 20,
        },
    },
    {
        "name": "Modelo · Escanteio: domínio de posse (30–80')",
        "hypothesis": UNTESTED + "O time com 65% ou mais da bola nos últimos 5 minutos, e alguma pressão, ganha o "
        "próximo escanteio mais vezes do que a odd ao vivo indica.",
        "config": {
            "minute_from": 30,
            "minute_to": 80,
            "pressure_side": "either",
            "pressure_min": 25,
            "pressure_minutes": 3,
            "min_possession_5": 65,
            "target": "next_corner_side",
            "cooldown_minutes": 10,
        },
    },
]


CARD_DEFAULT_RULES: list[dict[str, object]] = [
    {
        "name": "Modelo · Cartões: jogo pegado (30–75')",
        "hypothesis": UNTESTED
        + "Com muitas faltas nos últimos 10 minutos, o jogo esquenta e saem mais cartões do que a "
        "linha de cartões ao vivo prevê.",
        "config": {
            "minute_from": 30,
            "minute_to": 75,
            "pressure_side": "none",
            "min_fouls_10": 6,
            "target": "cards_over_main",
            "cooldown_minutes": 30,
        },
    },
    {
        "name": "Modelo · Cartões: placar apertado no fim (70–88')",
        "hypothesis": UNTESTED + "Com placar de um gol de diferença ou empate na reta final, quem está atrás faz falta "
        "para parar o jogo e saem mais cartões do que a linha prevê.",
        "config": {
            "minute_from": 70,
            "minute_to": 88,
            "pressure_side": "none",
            "min_fouls_10": 4,
            "target": "cards_over_main",
            "cooldown_minutes": 30,
        },
    },
    {
        "name": "Modelo · Cartões: árbitro rigoroso cedo (20–45')",
        "hypothesis": UNTESTED
        + "Quando já saíram 2 ou mais cartões até o fim do 1º tempo, o árbitro está rigoroso e o "
        "mercado subestima os cartões do resto do jogo.",
        "config": {
            "minute_from": 20,
            "minute_to": 45,
            "pressure_side": "none",
            "min_cards": 2,
            "target": "cards_over_main",
            "cooldown_minutes": 60,
        },
    },
]
DEFAULT_RULES.extend(CARD_DEFAULT_RULES)

# Catálogo no padrão dos produtos de análise ao vivo (pesquisa de 26/11/2026: CornerPro, InPlayGuru, Bet Angel,
# comunidade brasileira de trader esportivo). Janelas curtas, pelo menos 3 condições, uma entrada por jogo (silêncio de
# 120 min) e o mercado em que a estratégia é operada. Nenhuma tem desempenho público verificável: cada uma é hipótese
# nova e soma 1 no N. Os critérios de "ataques perigosos" e mapa de calor foram trocados por pressão, chutes e xG,
# o que já é outra hipótese, não a mesma regra.
CATALOG = "Estratégia comum entre traders (catálogo de 26/11/2026), ainda não testada. "
ONCE = 120  # silêncio maior que o jogo: uma entrada por jogo
CATALOG_RULES: list[dict[str, object]] = [
    {
        "name": "Catálogo · Escanteio limite HT (37HT)",
        "hypothesis": CATALOG + "Entre os minutos 34 e 40, com placar apertado, o time que pressiona e já forçou "
        "escanteio nos últimos 10 minutos faz sair mais um escanteio até o intervalo mais vezes do que a odd indica.",
        "config": {
            "minute_from": 34,
            "minute_to": 40,
            "max_goal_diff": 1,
            "pressure_side": "either",
            "pressure_min": 40,
            "pressure_minutes": 4,
            "min_corners_10": 1,
            "target": "corners_limit_ht",
            "cooldown_minutes": ONCE,
        },
    },
    {
        "name": "Catálogo · Escanteio limite FT (75FT)",
        "hypothesis": CATALOG + "Entre 74 e 80, com placar apertado e um time pressionando com 3+ chutes nos últimos "
        "10 minutos, sai mais um escanteio até o fim mais vezes do que a odd indica.",
        "config": {
            "minute_from": 74,
            "minute_to": 80,
            "max_goal_diff": 1,
            "pressure_side": "either",
            "pressure_min": 40,
            "pressure_minutes": 5,
            "min_shots_10": 3,
            "target": "corners_limit_ft",
            "cooldown_minutes": ONCE,
        },
    },
    {
        "name": "Catálogo · Escanteio limite FT (87FT)",
        "hypothesis": CATALOG + "Entre 85 e 89, com placar apertado e um time pressionando, sai mais um escanteio "
        "até o fim mais vezes do que a odd indica (quem está atrás joga na área).",
        "config": {
            "minute_from": 85,
            "minute_to": 89,
            "max_goal_diff": 1,
            "pressure_side": "either",
            "pressure_min": 35,
            "pressure_minutes": 3,
            "min_shots_10": 2,
            "target": "corners_limit_ft",
            "cooldown_minutes": ONCE,
        },
    },
    {
        "name": "Catálogo · Cantos asiáticos no fim (80FT)",
        "hypothesis": CATALOG + "Entre 80 e 84, com um time pressionando e escanteio recente, saem 2 ou mais "
        "escanteios até o fim (linha asiática = total + 1) mais vezes do que a odd indica.",
        "config": {
            "minute_from": 80,
            "minute_to": 84,
            "max_goal_diff": 1,
            "pressure_side": "either",
            "pressure_min": 40,
            "pressure_minutes": 5,
            "min_corners_10": 1,
            "target": "corners_asian_next",
            "cooldown_minutes": ONCE,
        },
    },
    {
        "name": "Catálogo · Corrida aos 5 escanteios (cedo)",
        "hypothesis": CATALOG + "Entre 12 e 30, com 2 a 4 escanteios no jogo, o time que pressiona chega primeiro a 5 "
        "escanteios mais vezes do que a odd indica.",
        "config": {
            "minute_from": 12,
            "minute_to": 30,
            "min_total_corners": 2,
            "max_total_corners": 4,
            "pressure_side": "either",
            "pressure_min": 35,
            "pressure_minutes": 4,
            "min_corners_10": 1,
            "target": "corner_race",
            "race_n": 5,
            "cooldown_minutes": ONCE,
        },
    },
    {
        "name": "Catálogo · Corrida aos 9 escanteios (zona)",
        "hypothesis": CATALOG + "Entre 55 e 80, com 12 a 15 escanteios no jogo, o time que pressiona chega primeiro a "
        "9 escanteios mais vezes do que a odd indica.",
        "config": {
            "minute_from": 55,
            "minute_to": 80,
            "min_total_corners": 12,
            "max_total_corners": 15,
            "pressure_side": "either",
            "pressure_min": 35,
            "pressure_minutes": 4,
            "min_corners_10": 1,
            "target": "corner_race",
            "race_n": 9,
            "cooldown_minutes": ONCE,
        },
    },
    {
        "name": "Catálogo · Over limite HT",
        "hypothesis": CATALOG + "Entre 30 e 40, com pressão forte, 2+ chutes no gol e chances claras (xG) nos últimos "
        "10 minutos, sai mais um gol até o intervalo mais vezes do que a odd indica.",
        "config": {
            "minute_from": 30,
            "minute_to": 40,
            "pressure_side": "either",
            "pressure_min": 45,
            "pressure_minutes": 5,
            "min_shots_on_10": 2,
            "min_xg_10": 0.3,
            "target": "goals_limit_ht",
            "cooldown_minutes": ONCE,
        },
    },
    {
        "name": "Catálogo · Over limite FT",
        "hypothesis": CATALOG + "Entre 70 e 85, com pressão forte, 2+ chutes no gol e chances claras (xG) nos últimos "
        "10 minutos, sai mais um gol até o fim mais vezes do que a odd indica.",
        "config": {
            "minute_from": 70,
            "minute_to": 85,
            "pressure_side": "either",
            "pressure_min": 45,
            "pressure_minutes": 5,
            "min_shots_on_10": 2,
            "min_xg_10": 0.3,
            "target": "goals_limit_ft",
            "cooldown_minutes": ONCE,
        },
    },
    {
        "name": "Catálogo · Gol no fim",
        "hypothesis": CATALOG + "Entre 75 e 80, com placar de até 1 gol de diferença e um time criando (3+ chutes em "
        "10 minutos), sai mais um gol até o fim mais vezes do que a odd indica.",
        "config": {
            "minute_from": 75,
            "minute_to": 80,
            "max_goal_diff": 1,
            "pressure_side": "either",
            "pressure_min": 40,
            "pressure_minutes": 4,
            "min_shots_10": 3,
            "target": "goals_limit_ft",
            "cooldown_minutes": ONCE,
        },
    },
    {
        "name": "Catálogo · +0,5 HT com 0 × 0 cedo",
        "hypothesis": CATALOG + "Entre 15 e 20, com 0 × 0 e algum time já pressionando, sai gol no 1º tempo mais vezes "
        "do que a odd indica.",
        "config": {
            "minute_from": 15,
            "minute_to": 20,
            "score_state": "level",
            "max_total_goals": 0,
            "pressure_side": "either",
            "pressure_min": 30,
            "pressure_minutes": 3,
            "min_shots_10": 2,
            "target": "goals_limit_ht",
            "cooldown_minutes": ONCE,
        },
    },
]
DEFAULT_RULES.extend(CATALOG_RULES)

# Modelos amplos que o catálogo substitui (janelas largas demais para quem opera escanteio): desligados, não apagados.
SUPERSEDED = (
    "Modelo · Escanteio: pressão com escanteios recentes (20–85')",
    "Modelo · Escanteio: domínio de posse (30–80')",
)


def register_defaults(db: Session, user_id: uuid.UUID, now: datetime) -> list[AlertRule]:
    """Registra as regras-modelo que o usuário ainda não tem (pelo nome). Cada uma soma 1 no N."""
    existing = set(db.scalars(select(AlertRule.name).where(AlertRule.user_id == user_id)))
    created = []
    for item in DEFAULT_RULES:
        name = str(item["name"])
        if name in existing:
            continue
        config = RuleConfig.model_validate(item["config"])
        rule = AlertRule(
            user_id=user_id,
            created_at=now,
            name=name,
            hypothesis=str(item["hypothesis"]),
            config=config.model_dump(),
            active=True,
        )
        db.add(rule)
        created.append(rule)
    db.commit()
    return created


def count_rules(db: Session, user_id: uuid.UUID) -> int:
    return int(db.scalar(select(func.count()).select_from(AlertRule).where(AlertRule.user_id == user_id)) or 0)


def _window_sum(snapshots: list[LiveSnapshot], side: str, key: str, minute: int, window: int = WINDOW) -> float:
    """Quanto o time acumulou numa estatística nos últimos `window` minutos (pela diferença entre fotos)."""
    current = snapshots[-1].stats.get(side, {}).get(key, 0.0) if snapshots else 0.0
    before = [s for s in snapshots if s.minute <= minute - window]
    base = before[-1].stats.get(side, {}).get(key, 0.0) if before else 0.0
    return max(0.0, float(current) - float(base))


def _activity(snapshots: list[LiveSnapshot], side: str, minute: int) -> float:
    """Chutes + escanteios do time nos últimos 10 minutos ("sinal de vida" da regra 101)."""
    return _window_sum(snapshots, side, "shots", minute) + _window_sum(snapshots, side, "corners", minute)


@dataclass(frozen=True)
class Check:
    ok: bool
    side: str | None
    reason: str


def card_total(snap: LiveSnapshot) -> int:
    """Cartões mostrados no jogo até a foto: amarelos + vermelhos dos dois times (condição das regras)."""
    return sum(int(snap.stats.get(side, {}).get(key, 0) or 0) for side in ("home", "away") for key in ("yellow", "red"))


# Contagem da casa no mercado "Total Cards" (odds ao vivo da API-Football), medida em 26/11/2026 contra os eventos:
# amarelo vale 1 e vermelho vale 2; o segundo amarelo aparece como um amarelo e um vermelho, e soma 3 para o jogador.
# A linha da casa pulava 2 a cada vermelho; liquidar pela contagem simples fazia o "mais" perder quase sempre.
CARD_POINTS = {"yellow": 1, "red": 2}


def card_points(events: list[LiveEvent]) -> int:
    """Total de cartões como a casa conta (amarelo 1, vermelho 2), pelos eventos do jogo."""
    return sum(_card_value(e) for e in events)


def _card_value(event: LiveEvent) -> int:
    if event.type != "Card":
        return 0
    detail = event.detail.lower()
    return CARD_POINTS["red"] if ("red" in detail or "second yellow" in detail) else CARD_POINTS["yellow"]


def _card_events(db: Session, match_id: int) -> list[LiveEvent]:
    """Cartões de jogadores do jogo. Cartão de técnico ou do banco (ex.: Thiago Carpini, técnico do Remo, em 26/11)
    aparece nos eventos, mas não nas estatísticas do time nem na conta das casas: fica de fora quando o elenco do jogo
    está gravado."""
    events = list(
        db.scalars(
            select(LiveEvent)
            .where(LiveEvent.match_id == match_id, LiveEvent.source == "api_football", LiveEvent.type == "Card")
            .order_by(LiveEvent.minute, LiveEvent.extra, LiveEvent.id)
        )
    )
    names = set(db.scalars(select(LivePlayer.name).where(LivePlayer.match_id == match_id)))
    last = db.scalars(
        select(LiveSnapshot)
        .where(LiveSnapshot.match_id == match_id, LiveSnapshot.source == "api_football")
        .order_by(LiveSnapshot.captured_at.desc())
        .limit(5)
    ).all()
    for snap in last:  # a API-Football guarda o elenco dentro da foto, com nome abreviado ("A. Galeano")
        names |= {str(p.get("name") or "") for p in ((snap.stats or {}).get("players") or {}).values()}
    words = {w for n in names for w in _name_words(n)}
    if not words:
        return events
    kept = [e for e in events if _name_words(e.player) & words]
    final = last[0] if last and last[0].status == "FT" else None
    if final is None or len(kept) == len(events):
        return kept
    return restore_by_team_stats(events, kept, final.stats or {})


def restore_by_team_stats(events: list[LiveEvent], kept: list[LiveEvent], stats: dict[str, Any]) -> list[LiveEvent]:
    """Devolve cartões que o filtro de técnico/banco tirou quando a estatística do time na foto final mostra mais
    cartões do que sobraram. Nas ligas menores a fonte manda o elenco incompleto (Plymouth × Mansfield, 19/12/2026:
    31 nomes, sem os três jogadores que levaram amarelo), e o cartão de jogador sumia. A estatística não conta o
    técnico nem o primeiro amarelo de quem sai por dois amarelos (auditoria de 27/12/2026, 519 jogos)."""
    kept_ids = {e.id for e in kept}
    out = list(kept)
    for side in ("home", "away"):
        team = stats.get(side) or {}
        if "yellow" not in team and "red" not in team:
            continue
        want_yellow, want_red = int(float(team.get("yellow", 0) or 0)), int(float(team.get("red", 0) or 0))
        mine = [e for e in kept if e.side == side]
        reds = [e for e in mine if _card_value(e) == CARD_POINTS["red"]]
        dropped = [e for e in events if e.side == side and e.id not in kept_ids]
        for e in dropped:
            if _card_value(e) == CARD_POINTS["red"] and len(reds) < want_red:
                out.append(e)
                reds.append(e)
        sent_off = {e.player for e in reds}
        yellows = [e for e in mine if _card_value(e) == CARD_POINTS["yellow"] and e.player not in sent_off]
        for e in dropped:
            if _card_value(e) != CARD_POINTS["yellow"]:
                continue
            if e.player in sent_off:  # primeiro amarelo de quem foi expulso: a estatística não conta, a casa conta
                out.append(e)
            elif len(yellows) < want_yellow:
                out.append(e)
                yellows.append(e)
    return sorted(out, key=lambda e: (e.minute, e.extra, e.id))


_LETTERS = str.maketrans(
    {
        "ø": "o",
        "Ø": "O",
        "æ": "ae",
        "Æ": "AE",
        "œ": "oe",
        "Œ": "OE",
        "ß": "ss",
        "ł": "l",
        "Ł": "L",
        "đ": "d",
        "Đ": "D",
        "ð": "d",
        "Ð": "D",
        "þ": "th",
        "Þ": "TH",
        "ı": "i",
    }
)  # letras que o NFKD não decompõe ("Bjørtuft" virava "bjrtuft" e o cartão de "Bjortuft" sumia, 09/12/2026)


def _name_words(name: str) -> set[str]:
    """Palavras do nome sem acento, com 3 letras ou mais: "Antonio Galeano" e "A. Galeano" têm "galeano" em comum."""
    text = unicodedata.normalize("NFKD", name.translate(_LETTERS)).encode("ascii", "ignore").decode().lower()
    return {w for w in re.split(r"[^a-z]+", text) if len(w) >= 3}


def no_cards_at_final(db: Session, match_id: int) -> bool:
    """Jogo encerrado sem nenhum cartão: última foto do ao vivo é a final (FT) e mostra 0 amarelos e 0 vermelhos nos
    dois times. Sem eventos de cartão e sem CSV (copas), a contagem ficava vazia e o jogo nunca era liquidado (Bayern ×
    Slavia Praha, 08/12/2026). Foto final com cartões e sem eventos continua sem contagem: a conta da casa (segundo
    amarelo = 3) precisa dos lances."""
    last = db.scalars(
        select(LiveSnapshot)
        .where(LiveSnapshot.match_id == match_id, LiveSnapshot.source == "api_football")
        .order_by(LiveSnapshot.captured_at.desc())
        .limit(1)
    ).first()
    return last is not None and last.status == "FT" and bool(last.stats) and _snapshot_card_points(last) == 0


def _snapshot_card_points(snap: LiveSnapshot) -> int:
    """Reserva quando não há eventos de cartão: amarelos + 2 × vermelhos das estatísticas."""
    return sum(
        int(snap.stats.get(side, {}).get("yellow", 0) or 0) + 2 * int(snap.stats.get(side, {}).get("red", 0) or 0)
        for side in ("home", "away")
    )


def is_prelive(config: dict[str, object] | None) -> bool:
    """Regra pré-live (avaliada antes do apito), guardada na mesma tabela das regras ao vivo."""
    return bool(config) and (config or {}).get("kind") == "prelive"


def _reds(events: list[LiveEvent], side: str) -> int:
    # O segundo amarelo também é expulsão (até 06/12/2026 só o "Red Card" contava).
    return sum(
        1
        for e in events
        if e.type == "Card" and ("red" in e.detail.lower() or "second yellow" in e.detail.lower()) and e.side == side
    )


def _scenario(name: str, hg: int, ag: int, favorite: str | None, events: list[LiveEvent]) -> bool:
    if name == "level":
        return hg == ag
    if abs(hg - ag) != 1:
        return False
    leader, trailer = ("home", "away") if hg > ag else ("away", "home")
    if name == "favorite_behind_by_1":
        return favorite == trailer
    if name == "leader_down_by_1":
        return _reds(events, leader) > _reds(events, trailer)
    return False


def shot_rate(snap: LiveSnapshot, side: str) -> float:
    """APPM v2: (todos os chutes + chutes no gol) do time por minuto. Na comparação com o índice de pressão do
    CornerPro (3 jogos, 18/12/2026) foi a combinação dos nossos dados que mais se aproximou (correlação 0,53 contra
    0,45 do APPM próprio)."""
    team = snap.stats.get(side, {})
    total = float(team.get("shots", 0) or 0) + float(team.get("shots_on", 0) or 0)
    return total / max(1, snap.minute)


def goal_between(snapshots: list[LiveSnapshot], minute_from: int, minute_to: int) -> bool:
    """Saiu gol entre os minutos (inclusive), pelas fotos até agora: placar da última foto antes da faixa contra o da
    última foto dentro dela. Sem foto antes da faixa, o ponto de partida é 0 × 0."""
    before = [s for s in snapshots if s.minute < minute_from]
    inside = [s for s in snapshots if minute_from <= s.minute <= minute_to]
    if not inside:
        return False
    start = (before[-1].home_goals + before[-1].away_goals) if before else 0
    return max(s.home_goals + s.away_goals for s in inside) > start


def needs_favorite(config: RuleConfig) -> bool:
    """A regra precisa saber o favorito das odds pré-jogo."""
    return bool(config.scenarios) or config.pressure_side == "favorite" or config.focus_not_favorite


def favorite_of(db: Session, match: Match) -> str | None:
    """O favorito pela média das casas no pré-jogo (foto de 1 h antes; sem ela, a antecipada). None se não houver."""
    for source in ("api_football", "api_football_early"):
        row = db.get(PrematchOdds, (match.id, source))
        q = ((row.prices or {}).get("market_avg") or {}).get("1x2") if row is not None else None
        if q and q.get("home") and q.get("away"):
            return "home" if float(q["home"]) < float(q["away"]) else "away"
    return None


def check(
    config: RuleConfig,
    snapshots: list[LiveSnapshot],
    points: list[pressure.PressurePoint],
    events: list[LiveEvent] | None = None,
    possession: list[tuple[int, float]] | None = None,
    favorite: str | None = None,
) -> Check:
    """`favorite`: "home" ou "away" pelas odds pré-jogo (só os cenários de placar usam)."""
    if not snapshots:
        return Check(False, None, "sem fotos")
    last = snapshots[-1]
    minute, hg, ag = last.minute, last.home_goals, last.away_goals
    if not config.minute_from <= minute <= config.minute_to:
        return Check(False, None, "fora da faixa de minutos")
    states = {
        "any": True,
        "level": hg == ag,
        "home_ahead": hg > ag,
        "away_ahead": ag > hg,
        "not_level": hg != ag,
    }
    if not states[config.score_state]:
        return Check(False, None, "placar diferente do pedido")
    if config.max_total_goals is not None and hg + ag > config.max_total_goals:
        return Check(False, None, "gols demais")
    if config.max_goal_diff is not None and abs(hg - ag) > config.max_goal_diff:
        return Check(False, None, "diferença de gols grande demais")
    if config.scenarios and not any(_scenario(s, hg, ag, favorite, events or []) for s in config.scenarios):
        return Check(False, None, "nenhum cenário de placar pedido")
    if config.no_goal_from is not None and goal_between(
        snapshots, config.no_goal_from, config.no_goal_to if config.no_goal_to is not None else 125
    ):
        return Check(False, None, "saiu gol na faixa de aborto")
    corners_now = _count(last, ("corners",))
    if corners_now < config.min_total_corners or (
        config.max_total_corners is not None and corners_now > config.max_total_corners
    ):
        return Check(False, None, "escanteios fora da faixa")
    if config.target in HT_TARGETS and last.status not in ("1H",):
        return Check(False, None, "mercado do 1º tempo fora do 1º tempo")
    shown = card_total(last)
    if shown < config.min_cards or (config.max_cards is not None and shown > config.max_cards):
        return Check(False, None, "cartões fora da faixa")
    if config.min_fouls_10 and sum(_window_sum(snapshots, side, "fouls", minute) for side in ("home", "away")) < (
        config.min_fouls_10
    ):
        return Check(False, None, "poucas faltas recentes")
    if config.pressure_side == "none":
        # Sem time em foco, as condições dos últimos 10 minutos valem para os dois times somados. Até 05/12/2026 elas
        # eram puladas aqui, e a regra "2 escanteios em 10 min" disparava sem escanteio recente nenhum.
        for key, wanted in (
            ("shots_on", config.min_shots_on_10),
            ("corners", config.min_corners_10),
            ("shots", config.min_shots_10),
            ("xg", config.min_xg_10),
        ):
            if wanted and sum(_window_sum(snapshots, side, key, minute) for side in ("home", "away")) < wanted:
                return Check(False, None, "poucos lances recentes")
        return Check(True, None, "condições de minuto e placar")
    if config.pressure_side == "losing":
        if hg == ag:
            return Check(False, None, "ninguém está perdendo")
        sides = ["home" if hg < ag else "away"]
    elif config.pressure_side == "either":
        sides = ["home", "away"]
    elif config.pressure_side == "favorite":
        if favorite not in ("home", "away"):
            return Check(False, None, "sem favorito pelas odds pré-jogo")
        sides = [favorite]
    else:
        sides = [config.pressure_side]
    if possession is None:  # o replay passa já calculada (é a mesma lista cortada no minuto)
        possession = live_insights.recent_possession(snapshots)
    strong = live_insights.strong_pressure(points) if config.require_strong_pressure else None
    for side in sides:
        other = "away" if side == "home" else "home"
        if pressure.sustained_minutes(points, side, config.pressure_min) < config.pressure_minutes:
            continue
        if _window_sum(snapshots, side, "shots_on", minute) < config.min_shots_on_10:
            continue
        team = last.stats.get(side, {})
        if int(team.get("shots_on", 0) or 0) < config.min_shots_on_total:
            continue
        if config.min_possession_total > 0 and float(team.get("possession", 0) or 0) < config.min_possession_total:
            continue
        if (
            config.max_possession_total is not None
            and float(team.get("possession", 0) or 0) > config.max_possession_total
        ):
            continue
        if config.focus_not_favorite and (favorite not in ("home", "away") or favorite == side):
            continue
        if config.min_appm_total > 0 or config.min_appm_10 > 0:
            if not live_insights.has_danger(snapshots):
                continue  # fonte sem chutes de dentro da área: sem APPM próprio
            if live_insights.danger(last, side) / max(1, minute) < config.min_appm_total:
                continue
            recent = sum(_window_sum(snapshots, side, k, minute) for k in live_insights.DANGER_KEYS)
            if recent / WINDOW < config.min_appm_10:
                continue
        if config.min_cg_total and live_insights.chance_equation(snapshots, side) < config.min_cg_total:
            continue
        if config.min_shot_rate_total > 0 and shot_rate(last, side) < config.min_shot_rate_total:
            continue
        if config.focus_score == "level_or_behind_1":
            mine, theirs = (hg, ag) if side == "home" else (ag, hg)
            if not (mine == theirs or theirs - mine == 1):
                continue
        if config.focus_score == "level_or_behind":
            mine, theirs = (hg, ag) if side == "home" else (ag, hg)
            if mine > theirs:
                continue
        if config.focus_score == "behind":
            mine, theirs = (hg, ag) if side == "home" else (ag, hg)
            if mine >= theirs:
                continue
        if config.focus_score == "ahead":
            mine, theirs = (hg, ag) if side == "home" else (ag, hg)
            if mine <= theirs:
                continue
        if config.recent_shots_on_or or config.recent_appm_or:
            shots_ok = bool(config.recent_shots_on_or) and (
                _window_sum(snapshots, side, "shots_on", minute) >= config.recent_shots_on_or
            )
            appm_ok = (
                bool(config.recent_appm_or)
                and live_insights.has_danger(snapshots)
                and sum(_window_sum(snapshots, side, k, minute) for k in live_insights.DANGER_KEYS) / WINDOW
                >= config.recent_appm_or
            )
            if not (shots_ok or appm_ok):
                continue
        if _window_sum(snapshots, side, "corners", minute) < config.min_corners_10:
            continue
        if config.min_corners_5 and _window_sum(snapshots, side, "corners", minute, 5) < config.min_corners_5:
            continue
        if config.min_shots_5 and _window_sum(snapshots, side, "shots", minute, 5) < config.min_shots_5:
            continue
        if config.min_activity_10 and _activity(snapshots, side, minute) < config.min_activity_10:
            continue
        if _window_sum(snapshots, side, "shots", minute) < config.min_shots_10:
            continue
        if _window_sum(snapshots, side, "xg", minute) < config.min_xg_10:
            continue
        if config.min_possession_5 > 0:
            if not possession:
                continue
            home_share = possession[-1][1]
            if (home_share if side == "home" else 100 - home_share) < config.min_possession_5:
                continue
        if config.red_card != "any":
            cards = events or []
            if config.red_card == "opponent_down" and _reds(cards, other) <= _reds(cards, side):
                continue
            if config.red_card == "no_red" and (_reds(cards, "home") or _reds(cards, "away")):
                continue
            if config.red_card == "focus_not_down" and _reds(cards, side) > _reds(cards, other):
                continue
        if config.require_strong_pressure and strong != side:
            continue
        if config.min_peak_pressure_ht:
            first = [getattr(p, side) for p in points if p.minute <= 45]
            if last.status != "2H" or not first or max(first) < config.min_peak_pressure_ht:
                continue
        if config.min_corner_lead_ht:
            half = halftime_snapshot(snapshots) if last.status == "2H" else None
            if half is None:
                continue
            if _count_side(half, side) - _count_side(half, other) < config.min_corner_lead_ht:
                continue
        return Check(True, side, "pressão sustentada")
    return Check(False, None, "pressão abaixo do pedido")


@dataclass(frozen=True)
class Progress:
    """Estado de cada condição de uma regra agora (lista de checagem da ficha do jogo, 19/12/2026). Só descreve: quem
    decide a entrada continua sendo `check` (o teste `test_alerts_progress` confere que os dois concordam)."""

    side: str | None
    items: list[tuple[str, bool]]

    @property
    def done(self) -> int:
        return sum(ok for _, ok in self.items)


def progress(
    config: RuleConfig,
    snapshots: list[LiveSnapshot],
    points: list[pressure.PressurePoint],
    events: list[LiveEvent] | None = None,
    possession: list[tuple[int, float]] | None = None,
    favorite: str | None = None,
) -> Progress | None:
    """As condições de `check`, uma a uma, sem parar na primeira que falha. Para mais de um time possível, devolve o
    que cumpre mais condições. None sem fotos."""
    if not snapshots:
        return None
    last = snapshots[-1]
    minute, hg, ag = last.minute, last.home_goals, last.away_goals
    game: list[tuple[str, bool]] = [
        (
            f"Janela {config.minute_from}'–{config.minute_to}' (agora {minute}')",
            config.minute_from <= minute <= config.minute_to,
        )
    ]
    states = {"any": True, "level": hg == ag, "home_ahead": hg > ag, "away_ahead": ag > hg, "not_level": hg != ag}
    if config.score_state != "any":
        game.append((f"Placar: {_SCORE_TEXT[config.score_state]}", states[config.score_state]))
    if config.max_total_goals is not None:
        game.append((f"No máximo {config.max_total_goals} gol(s)", hg + ag <= config.max_total_goals))
    if config.max_goal_diff is not None:
        game.append((f"Diferença de até {config.max_goal_diff} gol(s)", abs(hg - ag) <= config.max_goal_diff))
    if config.scenarios:
        game.append(
            (
                "Placar: " + " ou ".join(_SCENARIO_TEXT[s] for s in config.scenarios),
                any(_scenario(s, hg, ag, favorite, events or []) for s in config.scenarios),
            )
        )
    if config.no_goal_from is not None:
        to = config.no_goal_to if config.no_goal_to is not None else 125
        game.append(
            (f"Sem gol entre {config.no_goal_from}' e {to}'", not goal_between(snapshots, config.no_goal_from, to))
        )
    corners_now = _count(last, ("corners",))
    if config.min_total_corners or config.max_total_corners is not None:
        game.append(
            (
                "Escanteios no jogo na faixa",
                corners_now >= config.min_total_corners
                and (config.max_total_corners is None or corners_now <= config.max_total_corners),
            )
        )
    if config.target in HT_TARGETS:
        game.append(("1º tempo em andamento", last.status == "1H"))
    shown = card_total(last)
    if config.min_cards or config.max_cards is not None:
        game.append(
            ("Cartões na faixa", shown >= config.min_cards and (config.max_cards is None or shown <= config.max_cards))
        )
    if config.min_fouls_10:
        fouls = sum(_window_sum(snapshots, side, "fouls", minute) for side in ("home", "away"))
        game.append((f"{config.min_fouls_10}+ faltas em 10 min", fouls >= config.min_fouls_10))
    if config.pressure_side == "none":
        for key, wanted, text in (
            ("shots_on", config.min_shots_on_10, "chutes no gol"),
            ("corners", config.min_corners_10, "escanteios"),
            ("shots", config.min_shots_10, "chutes"),
            ("xg", config.min_xg_10, "xG"),
        ):
            if wanted:
                got = sum(_window_sum(snapshots, side, key, minute) for side in ("home", "away"))
                game.append((f"{_num(wanted)}+ {text} em 10 min (os dois)", got >= wanted))
        return Progress(None, game)
    if config.pressure_side == "losing":
        sides = [] if hg == ag else ["home" if hg < ag else "away"]
        if not sides:
            return Progress(None, [*game, ("Alguém perdendo", False)])
    elif config.pressure_side == "either":
        sides = ["home", "away"]
    elif config.pressure_side == "favorite":
        if favorite not in ("home", "away"):
            return Progress(None, [*game, ("Favorito conhecido pelas odds pré-jogo", False)])
        sides = [favorite]
    else:
        sides = [config.pressure_side]
    if possession is None:
        possession = recent_possession_of(snapshots)
    strong = live_insights.strong_pressure(points) if config.require_strong_pressure else None
    best: Progress | None = None
    for side in sides:
        other = "away" if side == "home" else "home"
        team = last.stats.get(side, {})
        items = list(game)
        got = pressure.sustained_minutes(points, side, config.pressure_min)
        label = (
            f"Pressão {_num(config.pressure_min)}+ por {config.pressure_minutes} min"
            if config.pressure_min > 0
            else "Índice de pressão calculado"
        )
        items.append((label, got >= config.pressure_minutes))
        if config.min_shots_on_10:
            items.append(
                (
                    f"{config.min_shots_on_10}+ chutes no gol em 10 min",
                    _window_sum(snapshots, side, "shots_on", minute) >= config.min_shots_on_10,
                )
            )
        if config.min_shots_on_total:
            items.append(
                (
                    f"{config.min_shots_on_total}+ chutes no gol no jogo",
                    int(team.get("shots_on", 0) or 0) >= config.min_shots_on_total,
                )
            )
        if config.min_possession_total > 0:
            items.append(
                (
                    f"Posse {_num(config.min_possession_total)}%+",
                    float(team.get("possession", 0) or 0) >= config.min_possession_total,
                )
            )
        if config.max_possession_total is not None:
            items.append(
                (
                    f"Posse de até {_num(config.max_possession_total)}%",
                    float(team.get("possession", 0) or 0) <= config.max_possession_total,
                )
            )
        if config.focus_not_favorite:
            items.append(("Não é o favorito pelas odds pré-jogo", favorite in ("home", "away") and favorite != side))
        if config.min_appm_total > 0 or config.min_appm_10 > 0:
            danger_ok = live_insights.has_danger(snapshots)
            if config.min_appm_total > 0:
                items.append(
                    (
                        f"APPM {_num(config.min_appm_total)}+ no jogo",
                        danger_ok and live_insights.danger(last, side) / max(1, minute) >= config.min_appm_total,
                    )
                )
            if config.min_appm_10 > 0:
                recent = sum(_window_sum(snapshots, side, k, minute) for k in live_insights.DANGER_KEYS)
                items.append(
                    (f"APPM {_num(config.min_appm_10)}+ em 10 min", danger_ok and recent / WINDOW >= config.min_appm_10)
                )
        if config.min_cg_total:
            items.append(
                (
                    f"CG {config.min_cg_total}+",
                    live_insights.chance_equation(snapshots, side) >= config.min_cg_total,
                )
            )
        if config.min_shot_rate_total > 0:
            items.append(
                (
                    f"Chutes por minuto {_num(config.min_shot_rate_total)}+",
                    shot_rate(last, side) >= config.min_shot_rate_total,
                )
            )
        mine, theirs = (hg, ag) if side == "home" else (ag, hg)
        if config.focus_score == "level_or_behind_1":
            items.append(("Empatando ou perdendo por 1", mine == theirs or theirs - mine == 1))
        if config.focus_score == "level_or_behind":
            items.append(("Empatando ou perdendo", mine <= theirs))
        if config.focus_score == "behind":
            items.append(("Perdendo", mine < theirs))
        if config.focus_score == "ahead":
            items.append(("Ganhando", mine > theirs))
        if config.recent_shots_on_or or config.recent_appm_or:
            shots_ok = bool(config.recent_shots_on_or) and (
                _window_sum(snapshots, side, "shots_on", minute) >= config.recent_shots_on_or
            )
            appm_ok = (
                bool(config.recent_appm_or)
                and live_insights.has_danger(snapshots)
                and sum(_window_sum(snapshots, side, k, minute) for k in live_insights.DANGER_KEYS) / WINDOW
                >= config.recent_appm_or
            )
            items.append(("Atacou agora (chute no gol ou APPM em 10 min)", shots_ok or appm_ok))
        if config.min_corners_10:
            items.append(
                (
                    f"{config.min_corners_10}+ escanteios em 10 min",
                    _window_sum(snapshots, side, "corners", minute) >= config.min_corners_10,
                )
            )
        if config.min_corners_5:
            items.append(
                (
                    f"{config.min_corners_5}+ escanteio em 5 min",
                    _window_sum(snapshots, side, "corners", minute, 5) >= config.min_corners_5,
                )
            )
        if config.min_shots_5:
            items.append(
                (
                    f"{config.min_shots_5}+ chute em 5 min",
                    _window_sum(snapshots, side, "shots", minute, 5) >= config.min_shots_5,
                )
            )
        if config.min_activity_10:
            items.append(
                (
                    f"{config.min_activity_10}+ chute ou escanteio em 10 min",
                    _activity(snapshots, side, minute) >= config.min_activity_10,
                )
            )
        if config.min_shots_10:
            items.append(
                (
                    f"{config.min_shots_10}+ chutes em 10 min",
                    _window_sum(snapshots, side, "shots", minute) >= config.min_shots_10,
                )
            )
        if config.min_xg_10:
            items.append(
                (
                    f"xG {_num(config.min_xg_10)}+ em 10 min",
                    _window_sum(snapshots, side, "xg", minute) >= config.min_xg_10,
                )
            )
        if config.min_possession_5 > 0:
            share = (possession[-1][1] if side == "home" else 100 - possession[-1][1]) if possession else None
            items.append(
                (
                    f"Posse {_num(config.min_possession_5)}%+ em 5 min",
                    share is not None and share >= config.min_possession_5,
                )
            )
        if config.red_card != "any":
            cards = events or []
            ok = {
                "opponent_down": _reds(cards, other) > _reds(cards, side),
                "no_red": not (_reds(cards, "home") or _reds(cards, "away")),
                "focus_not_down": _reds(cards, side) <= _reds(cards, other),
            }[config.red_card]
            items.append((_RED_TEXT[config.red_card].capitalize(), ok))
        if config.require_strong_pressure:
            items.append(("Selo Forte Pressão", strong == side))
        if config.min_peak_pressure_ht:
            first = [getattr(p, side) for p in points if p.minute <= 45]
            items.append(
                (
                    f"Pico de pressão {_num(config.min_peak_pressure_ht)}+ no 1º tempo",
                    last.status == "2H" and bool(first) and max(first) >= config.min_peak_pressure_ht,
                )
            )
        if config.min_corner_lead_ht:
            half = halftime_snapshot(snapshots) if last.status == "2H" else None
            items.append(
                (
                    f"{config.min_corner_lead_ht}+ escanteios à frente no intervalo",
                    half is not None
                    and _count_side(half, side) - _count_side(half, other) >= config.min_corner_lead_ht,
                )
            )
        candidate = Progress(side, items)
        if best is None or candidate.done > best.done:
            best = candidate
    return best


def recent_possession_of(snapshots: list[LiveSnapshot]) -> list[tuple[int, float]]:
    return live_insights.recent_possession(snapshots)


def evaluate(
    db: Session, user_id: uuid.UUID, match: Match, now: datetime, source: str = "api_football"
) -> list[AlertEvent]:
    rules = list(db.scalars(select(AlertRule).where(AlertRule.user_id == user_id, AlertRule.active.is_(True))))
    if not rules:
        return []
    snapshots = list(
        db.scalars(
            select(LiveSnapshot)
            .where(LiveSnapshot.match_id == match.id, LiveSnapshot.source == source)
            .order_by(LiveSnapshot.captured_at)
        )
    )
    if not snapshots:
        return []
    points = pressure.series(pressure.snapshot_points(snapshots))
    events = list(db.scalars(select(LiveEvent).where(LiveEvent.match_id == match.id, LiveEvent.source == source)))
    last = snapshots[-1]
    live_odds = db.scalar(
        select(LiveOdds).where(LiveOdds.match_id == match.id).order_by(LiveOdds.captured_at.desc()).limit(1)
    )
    odds_state: str | None = None  # por que a foto de odds não vale (vai para o registro de bloqueios)
    if live_odds is None:
        odds_state = "odds_missing"
    elif live_odds.blocked:
        odds_state, live_odds = "odds_blocked", None
    elif abs(as_utc(live_odds.captured_at) - as_utc(last.captured_at)) > MARKET_MAX_AGE:
        odds_state, live_odds = "odds_stale", None
    chance = _ModelChance(db, match, last, events)
    names = {
        "home": (db.get(Team, match.home_team_id) or Team(name="Mandante")).name,
        "away": (db.get(Team, match.away_team_id) or Team(name="Visitante")).name,
    }
    created = []
    blocked = False
    favorite: str | None = None  # lido só se alguma regra usa cenários de placar
    for rule in rules:
        if is_prelive(rule.config):
            continue  # avaliada antes do apito (services/prelive.py)
        config = RuleConfig.model_validate(rule.config)
        if needs_favorite(config) and favorite is None:
            favorite = favorite_of(db, match) or "unknown"
        result = check(config, snapshots, points, events, favorite=favorite)
        if not result.ok:
            continue
        previous = db.scalar(
            select(func.max(AlertEvent.minute)).where(AlertEvent.rule_id == rule.id, AlertEvent.match_id == match.id)
        )
        if previous is not None and last.minute - previous < config.cooldown_minutes:
            continue
        who = f" Pressão de {names[result.side]}." if result.side else ""
        line, odd, fair = market_at(live_odds, config.target, result.side, last, config.race_n, config.max_line_ahead)
        if odd is None:
            # Sem preço do mercado-alvo (casa travou, foto velha ou mercado inexistente no jogo): não dispara. Uma
            # entrada sem odd não mede nada e só enchia o Diário; a regra pode disparar no minuto seguinte com preço.
            record_block(
                db, rule, match, odds_state or "market_missing", now, last, result.side, config.target,
                None, None, None, chance(config.target, result.side, None),
            )  # fmt: skip
            blocked = True
            continue
        if not price_ok(config, odd):
            # Odd fora da faixa da regra: espera o minuto em que ela chega lá (e fica no registro de bloqueios).
            reason = "odd_below_min" if config.min_odd is not None and odd < config.min_odd else "odd_above_max"
            record_block(
                db, rule, match, reason, now, last, result.side, config.target,
                line, odd, fair, chance(config.target, result.side, line),
            )  # fmt: skip
            blocked = True
            continue
        price = f" Mercado agora: odd {odd:.2f} ({fair:.0%} sem a margem)." if fair else ""
        event = AlertEvent(
            side=result.side,
            market=config.target,
            line=line,
            odd=odd,
            fair=fair,
            model_p=chance(config.target, result.side, line),
            rule_id=rule.id,
            match_id=match.id,
            at=now,
            minute=last.minute,
            home_goals=last.home_goals,
            away_goals=last.away_goals,
            message=(
                f"{rule.name}: {names['home']} {last.home_goals} × {last.away_goals} {names['away']}, "
                f"{last.minute}'.{who}{price} "
                + (
                    "Dados ao vivo da Sportmonks, com cerca de 1 minuto de atraso."
                    if source == "sportmonks"
                    else "Dados da API-Football, com cerca de 1 minuto de atraso."
                )
            ),
        )
        db.add(event)
        created.append(event)
        if market_families.announced(config.target):  # escanteios e cartões sem aviso (31/12/2026)
            notifications.notify(
                db, user_id, "alert", f"Alerta: {rule.name}", event.message, f"/ao-vivo?jogo={match.id}", now
            )
    if created or blocked:
        db.commit()
    return created


class _ModelChance:
    """Chance do modelo ao vivo v2 para o mercado de um alerta, no minuto da última foto (só registro, 30/12/2026).
    A força dos times (odds pré-jogo sem margem) é lida uma vez por jogo e só se algum alerta ou bloqueio precisar;
    qualquer falha devolve None sem derrubar a avaliação das regras."""

    def __init__(self, db: Session, match: Match, last: LiveSnapshot, events: list[LiveEvent]) -> None:
        self.db, self.match, self.last, self.events = db, match, last, events
        self.lambdas: tuple[float, float] | None = None

    def __call__(self, target: str | None, side: str | None, line: float | None) -> float | None:
        if target is None or not target.startswith(("goals_limit", "next_goal", "over_main")):
            return None
        try:
            if self.lambdas is None:
                from intellisports.services import live  # live importa alerts: import tardio

                self.lambdas, _ = live.prematch_lambdas(self.db, self.match)
            s = self.last
            p = live_model.model_chance(
                target, side, line, self.lambdas[0], self.lambdas[1], s.status, s.minute, s.extra,
                s.home_goals, s.away_goals, _reds(self.events, "home"), _reds(self.events, "away"),
            )  # fmt: skip
        except Exception:
            logger.exception("falha na chance do modelo v2 do alerta", extra={"match_id": self.match.id})
            return None
        return round(p, 4) if p is not None else None


def record_block(
    db: Session,
    rule: AlertRule,
    match: Match,
    reason: str,
    now: datetime,
    last: LiveSnapshot,
    side: str | None,
    market: str | None,
    line: float | None,
    odd: float | None,
    fair: float | None,
    model_p: float | None,
) -> AlertBlock:
    """Guarda (ou atualiza) o bloqueio de uma regra num jogo por um motivo: a primeira vez fica com o minuto e o
    placar; as seguintes só somam `count` e trocam o último minuto e o último preço visto."""
    row = db.scalar(
        select(AlertBlock).where(
            AlertBlock.rule_id == rule.id, AlertBlock.match_id == match.id, AlertBlock.reason == reason
        )
    )
    if row is None:
        row = AlertBlock(
            rule_id=rule.id,
            match_id=match.id,
            reason=reason,
            first_at=now,
            last_at=now,
            first_minute=last.minute,
            last_minute=last.minute,
            home_goals=last.home_goals,
            away_goals=last.away_goals,
            count=1,
            side=side,
            market=market,
            line=line,
            odd=odd,
            fair=fair,
            model_p=model_p,
        )
        db.add(row)
        db.flush()
        return row
    row.count = (row.count or 0) + 1
    row.last_at, row.last_minute = now, last.minute
    row.side = side or row.side
    if odd is not None:
        row.line, row.odd, row.fair = line, odd, fair
    if model_p is not None:
        row.model_p = model_p
    return row


def evaluate_safely(
    db: Session, user_id: uuid.UUID, match: Match, now: datetime, source: str = "api_football"
) -> list[AlertEvent]:
    """Avalia as regras sem derrubar a coleta: uma falha (ex.: um campo que o banco recusa) desfaz só os alertas
    daquele jogo e fica no log. Em 26/11/2026 um mercado com nome maior que o campo derrubava o ciclo do coletor a cada
    minuto (a regra tentava de novo porque o alerta nunca ficava gravado)."""
    try:
        return evaluate(db, user_id, match, now, source)
    except Exception:
        db.rollback()
        logger.exception("falha ao avaliar as regras de alerta", extra={"match_id": match.id})
        return []


def _ladder_price(ladder: dict[str, Any] | None, line: float) -> tuple[float, float] | None:
    """(odd do "mais", chance sem margem) na linha pedida da escada; 3 vias quando há "exatamente"."""
    if not ladder:
        return None
    q = ladder.get(f"{line:g}")
    if not q:
        return None
    keys = ["over", "exactly", "under"] if "exactly" in q else ["over", "under"]
    fair = odds_math.fair_probabilities([q[k] for k in keys])
    return float(q["over"]), fair[0]


def _ladder_over_profit(line: float, odd: float, total: int) -> float:
    """ "Over N" da escada de 3 vias de escanteios: ganha com mais de N; com exatamente N perde (o "Exactly" é outro
    resultado da casa, não devolução). Até 05/12/2026 o empate era liquidado como devolvido."""
    return odd - 1.0 if total > line else -1.0


def price_ok(config: RuleConfig, odd: float) -> bool:
    """A odd do mercado-alvo está na faixa da regra (sem mínima nem máxima, qualquer odd)."""
    return (config.min_odd is None or odd >= config.min_odd) and (config.max_odd is None or odd <= config.max_odd)


def house_corner_total(ladder: Any, ours: float) -> float:
    """Escanteios que a casa conta agora: a escada de 3 vias começa no total dela + 1 (Over/Exactly/Under N); sem
    escada, a nossa contagem. A nossa foto pode atrasar em relação à casa (Adelaide × Newcastle, 20/12/2026)."""
    if isinstance(ladder, dict):
        lines = [float(k) for k in ladder if str(k).replace(".", "", 1).isdigit()]
        if lines:
            return min(lines) - 1
    return ours


def market_at(
    row: LiveOdds | None,
    target: str,
    side: str | None,
    snap: LiveSnapshot | None = None,
    race_n: int = 5,
    max_line_ahead: float | None = None,
) -> tuple[float | None, float | None, float | None]:
    """(linha, odd, chance sem margem) do mercado-alvo na foto de odds ao vivo; tudo vazio se não houver."""
    if row is None:
        return None, None, None
    markets = row.markets or {}
    if target in ASIAN_MAIN_TARGETS:
        if snap is None:
            return None, None, None
        q = markets.get("corners" if target == "corners_asian_main" else "corners_ht")
        if not q or q.get("line") is None or float(q["line"]) <= _count(snap, ("corners",)):
            return None, None, None
        if max_line_ahead is not None:
            ladder = markets.get("corners_ladder" if target == "corners_asian_main" else "corners_ht_ladder")
            total = house_corner_total(ladder, _count(snap, ("corners",)))
            if not total < float(q["line"]) <= total + max_line_ahead + 1e-9:
                return None, None, None  # linha da casa alta demais (ou já batida): espera a linha certa
        fair = odds_math.fair_probabilities([q["over"], q["under"]])
        return float(q["line"]), float(q["over"]), fair[0]
    if target in LIMIT_TARGETS or target in ("corners_asian_next", "corners_asian_ht"):
        if snap is None:
            return None, None, None
        goals = snap.home_goals + snap.away_goals
        corners = _count(snap, ("corners",))
        if target in ("corners_asian_next", "corners_asian_ht"):
            q = markets.get("corners" if target == "corners_asian_next" else "corners_ht")
            if not q or q.get("line") is None or abs(float(q["line"]) - (corners + 1)) > 1e-9:
                return None, None, None
            fair = odds_math.fair_probabilities([q["over"], q["under"]])
            return float(q["line"]), float(q["over"]), fair[0]
        if target.startswith("goals"):
            line = goals + 0.5
            key = "goals_ladder" if target == "goals_limit_ft" else "goals_ht_ladder"
        else:
            line = float(corners)  # escada de 3 vias: "Over N" = mais de N = ao menos mais um escanteio
            key = "corners_ladder" if target == "corners_limit_ft" else "corners_ht_ladder"
        priced = _ladder_price(markets.get(key), line)
        if priced is None and target == "goals_limit_ft":
            q = markets.get("ou")
            if q and q.get("line") is not None and abs(float(q["line"]) - line) < 1e-9:
                priced = (float(q["over"]), odds_math.fair_probabilities([q["over"], q["under"]])[0])
        if priced is None:
            return None, None, None
        return line, priced[0], priced[1]
    if target == "corner_race" and side in ("home", "away"):
        q = (markets.get("corner_race") or {}).get(str(race_n))
        if not q:
            return None, None, None
        fair = odds_math.fair_probabilities([q["home"], q["neither"], q["away"]])
        return float(race_n), float(q[side]), fair[0] if side == "home" else fair[2]
    if target == "next_goal_side" and side in ("home", "away"):
        q = markets.get("next_goal")
        if not q:
            return None, None, None
        fair = odds_math.fair_probabilities([q["home"], q["none"], q["away"]])
        return None, float(q[side]), fair[0] if side == "home" else fair[2]
    if target == "next_corner_side" and side in ("home", "away"):
        q = markets.get("next_corner")
        if not q:
            return None, None, None
        fair = odds_math.fair_probabilities([q["home"], q["away"]])
        return None, float(q[side]), fair[0] if side == "home" else fair[1]
    if target in ("over_main", "corners_over_main", "cards_over_main"):
        q = markets.get({"over_main": "ou", "corners_over_main": "corners", "cards_over_main": "cards"}[target])
        if not q or q.get("line") is None:
            return None, None, None
        fair = odds_math.fair_probabilities([q["over"], q["under"]])
        return float(q["line"]), float(q["over"]), fair[0]
    return None, None, None


def _corners_at(snapshots: list[LiveSnapshot], side: str) -> list[tuple[datetime, int]]:
    return [(as_utc(s.captured_at), int(s.stats.get(side, {}).get("corners", 0) or 0)) for s in snapshots]


_SNAPSHOT_CACHE: ContextVar[dict[int, list[LiveSnapshot]] | None] = ContextVar("_snapshot_cache", default=None)


@contextmanager
def snapshot_cache() -> Iterator[None]:
    """Lê as fotos de cada jogo uma vez só dentro do bloco (telas que liquidam centenas de entradas de uma vez).

    Só para leitura: dentro do bloco, fotos novas gravadas depois da primeira leitura não aparecem."""
    token = _SNAPSHOT_CACHE.set({})
    prints = _FINGERPRINTS.set({})
    try:
        yield
    finally:
        _FINGERPRINTS.reset(prints)
        _SNAPSHOT_CACHE.reset(token)


def _corner_snapshots(db: Session, match_id: int) -> list[LiveSnapshot]:
    cache = _SNAPSHOT_CACHE.get()
    if cache is not None and match_id in cache:
        return cache[match_id]
    snaps = list(
        db.scalars(
            select(LiveSnapshot)
            .where(LiveSnapshot.match_id == match_id, LiveSnapshot.source == "api_football")
            .order_by(LiveSnapshot.captured_at)
        )
    )
    if cache is not None:
        cache[match_id] = snaps
    return snaps


def next_corner_side(snapshots: list[LiveSnapshot], at: datetime) -> str | None:
    """De quem foi o primeiro escanteio depois do disparo: "home", "away", "both" (os dois na mesma foto, sem como
    saber a ordem) ou None (nenhum ainda)."""
    before = [s for s in snapshots if as_utc(s.captured_at) <= at]
    if not before:
        return None
    base = {side: int(before[-1].stats.get(side, {}).get("corners", 0) or 0) for side in ("home", "away")}
    for snap in snapshots:
        if as_utc(snap.captured_at) <= at:
            continue
        grew = [side for side in ("home", "away") if int(snap.stats.get(side, {}).get("corners", 0) or 0) > base[side]]
        if len(grew) == 2:
            return "both"
        if grew:
            return grew[0]
    return None


def halftime_snapshot(snaps: list[LiveSnapshot]) -> LiveSnapshot | None:
    """A foto do intervalo (ou a última do 1º tempo, se já começou o 2º); None se o 1º tempo não acabou ou se a
    coleta parou antes dos 45 minutos (a contagem do intervalo não é conhecida)."""
    half = next((s for s in snaps if s.status == "HT"), None)
    if half is not None:
        return half
    if any(s.status in ("2H", "FT", "AET", "PEN", "ET", "BT", "P") for s in snaps):
        first = [s for s in snaps if s.status == "1H"]
        return first[-1] if first and first[-1].minute >= 45 else None
    return None


def _goals_at_halftime(db: Session, match: Match, snaps: list[LiveSnapshot]) -> int | None:
    """Gols no intervalo: pela foto; se a coleta parou antes dos 45', pelos eventos, que só valem com a foto final."""
    half = halftime_snapshot(snaps)
    if half is not None:
        return half.home_goals + half.away_goals
    final = _final_of(snaps)
    if final is None:
        return None
    minutes = list(
        db.scalars(
            select(LiveEvent.minute).where(
                LiveEvent.match_id == match.id,
                LiveEvent.source == "api_football",
                LiveEvent.type == "Goal",
                LiveEvent.detail != "Missed Penalty",
            )
        )
    )
    if len(minutes) != final.home_goals + final.away_goals:
        return None  # lista de eventos incompleta
    return sum(1 for minute in minutes if minute <= 45)


def _stalled(snaps: list[LiveSnapshot]) -> bool:
    """Coleta parada no meio do jogo e ainda sem a foto final: "não saiu mais nada" não se sabe."""
    return bool(snaps) and _final_of(snaps) is None


def race_winner(snaps: list[LiveSnapshot], n: int) -> str | None:
    """Quem chegou primeiro a N escanteios: home, away, both (na mesma foto) ou None (ninguém ainda)."""
    for snap in snaps:
        reached = [s for s in ("home", "away") if int(snap.stats.get(s, {}).get("corners", 0) or 0) >= n]
        if len(reached) == 2:
            return "both"
        if reached:
            return reached[0]
    return None


def _goals_after(db: Session, alert: AlertEvent) -> list[LiveEvent]:
    return list(
        db.scalars(
            select(LiveEvent)
            .where(
                LiveEvent.match_id == alert.match_id,
                LiveEvent.source == "api_football",
                LiveEvent.type == "Goal",
                LiveEvent.detail != "Missed Penalty",
                LiveEvent.minute > alert.minute,
            )
            .order_by(LiveEvent.minute, LiveEvent.extra)
        )
    )


def settle(db: Session, alert: AlertEvent) -> float | None:
    """Lucro de 1 unidade à odd gravada no disparo; None se ainda não dá para saber ou se não havia odd."""
    if alert.odd is None or alert.market is None:
        return None
    match = db.get(Match, alert.match_id)
    if match is None:
        return None
    if (alert.market or "").startswith("pre_"):
        from intellisports.services import prelive

        return prelive.settle(match, alert)
    finished = match.status == "finished"
    if alert.market == "next_goal_side":
        goals = _goals_after(db, alert)
        if goals:
            return alert.odd - 1.0 if goals[0].side == alert.side else -1.0
        return -1.0 if finished and not _stalled(_corner_snapshots(db, alert.match_id)) else None
    if alert.market == "over_main" and finished and alert.line is not None:
        if match.home_goals is None or match.away_goals is None:
            return None
        return settlement.profit("ou", alert.line, "over", alert.odd, match.home_goals, match.away_goals)
    if alert.market == "next_corner_side":
        snaps = _corner_snapshots(db, alert.match_id)
        first = next_corner_side(snaps, as_utc(alert.at))
        if first == "both":
            return 0.0  # dois escanteios entre duas fotos: não dá para saber a ordem, conta como devolvida
        if first is not None:
            return alert.odd - 1.0 if first == alert.side else -1.0
        return 0.0 if finished and not _stalled(snaps) else None  # sem mais escanteios: a casa devolve a aposta
    if alert.market in ("goals_limit_ht", "corners_limit_ht") and alert.line is not None:
        snaps = _corner_snapshots(db, alert.match_id)
        # O "mais" já ganho numa foto do 1º tempo não volta atrás: não precisa esperar a foto do intervalo, que
        # falta quando a coleta para (19/12/2026, Osasuna × Villarreal: 3º gol aos 31', coleta parada no intervalo).
        # Vale a foto mais recente do 1º tempo, não a primeira que passou da linha: gol anulado pelo VAR some da foto
        # seguinte, e o resultado volta a ficar em aberto (pedido do usuário, 19/12/2026).
        in_first = [s for s in snaps if s.status == "1H" and as_utc(s.captured_at) > as_utc(alert.at)]
        if in_first and halftime_snapshot(snaps) is None:  # com a foto do intervalo, vale ela (abaixo)
            latest = in_first[-1]
            if alert.market == "goals_limit_ht":
                if latest.home_goals + latest.away_goals > alert.line:
                    return alert.odd - 1.0
            elif _count(latest, ("corners",)) > alert.line:
                return alert.odd - 1.0
        if alert.market == "corners_limit_ht":
            half = halftime_snapshot(snaps)
            return None if half is None else _ladder_over_profit(alert.line, alert.odd, _count(half, ("corners",)))
        goals_ht = _goals_at_halftime(db, match, snaps)
        return None if goals_ht is None else settlement.profit("ou", alert.line, "over", alert.odd, goals_ht, 0)
    if alert.market in ("corners_asian_ht", "corners_asian_main_ht") and alert.line is not None:
        # Linha asiática (inteira): exatamente a linha no intervalo devolve; mais que ela ganha.
        half = halftime_snapshot(_corner_snapshots(db, alert.match_id))
        if half is None:
            return None
        return settlement.profit("ou", alert.line, "over", alert.odd, _count(half, ("corners",)), 0)
    if alert.market in ("goals_limit_ft", "corners_limit_ft", "corners_asian_next", "corners_asian_main") and (
        alert.line is not None
    ):
        if not finished:
            return None
        if alert.market == "goals_limit_ft":
            if match.home_goals is None or match.away_goals is None:
                return None
            total = match.home_goals + match.away_goals
        else:
            found = _final_corners(db, match, _corner_snapshots(db, alert.match_id))
            if found is None:
                return None
            total = found
            if alert.market == "corners_limit_ft":
                return _ladder_over_profit(alert.line, alert.odd, total)
        return settlement.profit("ou", alert.line, "over", alert.odd, total, 0)
    if alert.market == "corner_race" and alert.line is not None:
        snaps = _corner_snapshots(db, alert.match_id)
        winner = race_winner(snaps, int(alert.line))
        if winner == "both":
            return 0.0  # os dois chegaram entre duas fotos: sem como saber quem foi primeiro, conta como devolvida
        if winner is not None:
            return alert.odd - 1.0 if winner == alert.side else -1.0
        return -1.0 if finished and not _stalled(snaps) else None
    if alert.market == "cards_over_main" and finished and alert.line is not None:
        snaps = _corner_snapshots(db, alert.match_id)
        final = _final_of(snaps)
        events = _card_events(db, alert.match_id) if final is not None or not snaps else []
        if events:
            return settlement.profit("ou", alert.line, "over", alert.odd, card_points(events), 0)
        if final is None:
            return None
        return settlement.profit("ou", alert.line, "over", alert.odd, _snapshot_card_points(final), 0)
    if alert.market == "corners_over_main" and finished and alert.line is not None:
        found = _final_corners(db, match, _corner_snapshots(db, alert.match_id))
        if found is None:
            return None
        return settlement.profit("ou", alert.line, "over", alert.odd, found, 0)
    return None


FINAL_STATUSES = ("FT", "AET", "PEN")


def _final_of(snaps: list[LiveSnapshot]) -> LiveSnapshot | None:
    """A última foto, se for a final. Foto parada no meio do jogo (coletor travado) não liquida (12/12/2026)."""
    return snaps[-1] if snaps and snaps[-1].status in FINAL_STATUSES else None


def _final_corners(db: Session, match: Match, snaps: list[LiveSnapshot]) -> int | None:
    """Escanteios no fim: foto final do ao vivo; sem ela, o CSV; senão, ainda sem resultado."""
    final = _final_of(snaps)
    if final is not None:
        return _count(final, ("corners",))
    if match.home_corners is not None and match.away_corners is not None:
        return match.home_corners + match.away_corners
    return None


@dataclass(frozen=True)
class RuleStats:
    alerts: int
    evaluated: int  # alertas de jogos já encerrados
    goal_after: int  # com gol nos 15 minutos seguintes
    with_odds: int = 0  # alertas com odd ao vivo gravada no disparo
    settled: int = 0  # desses, já decididos
    wins: float = 0.0  # meio ganho conta meio
    profit: float = 0.0  # 1 unidade por alerta, à odd do disparo
    avg_odd: float | None = None
    market_prob: float | None = None  # chance média que o mercado dava (sem margem)


def _win_share(result: float, odd: float) -> float:
    """1 = ganhou, 0,5 = meio ganho, 0 = devolvida ou perdida."""
    if result <= 1e-9:
        return 0.0
    return 1.0 if result >= (odd - 1.0) - 1e-9 else 0.5


def rule_stats(db: Session, rule_id: int) -> RuleStats:
    events = list(db.scalars(select(AlertEvent).where(AlertEvent.rule_id == rule_id)))
    evaluated = goal_after = settled = 0
    wins = profit = 0.0
    odds: list[float] = []
    probs: list[float] = []
    for e in events:
        result, _ = outcome(db, e, with_resolution=False)
        if e.odd is not None and result is not None:
            settled += 1
            profit += result
            wins += _win_share(result, e.odd)
            odds.append(e.odd)
            if e.fair is not None:
                probs.append(e.fair)
        match = db.get(Match, e.match_id)
        if match is None or match.status != "finished":
            continue
        evaluated += 1
        goal = db.scalar(
            select(func.count())
            .select_from(LiveEvent)
            .where(
                LiveEvent.match_id == e.match_id,
                LiveEvent.type == "Goal",
                LiveEvent.detail != "Missed Penalty",
                LiveEvent.minute > e.minute,
                LiveEvent.minute <= e.minute + FOLLOW_UP_MINUTES,
            )
        )
        goal_after += 1 if goal else 0
    return RuleStats(
        alerts=len(events),
        evaluated=evaluated,
        goal_after=goal_after,
        with_odds=sum(1 for e in events if e.odd is not None),
        settled=settled,
        wins=wins,
        profit=profit,
        avg_odd=sum(odds) / len(odds) if odds else None,
        market_prob=sum(probs) / len(probs) if probs else None,
    )


# --- Quando e como cada entrada foi decidida (Diário) --------------------------------------------------------------


@dataclass(frozen=True)
class Resolution:
    minute: int | None  # minuto do jogo em que ficou decidida
    at: datetime | None  # hora (UTC) em que a fonte mostrou o lance que decidiu
    text: str  # em português, com {home} e {away} para os nomes dos times


def _br(value: float) -> str:
    """Número no formato brasileiro (7,5)."""
    return f"{value:g}".replace(".", ",")


def _count_side(snap: LiveSnapshot, side: str) -> int:
    return int(snap.stats.get(side, {}).get("corners", 0) or 0)


def _count(snap: LiveSnapshot, keys: tuple[str, ...]) -> int:
    return sum(int(snap.stats.get(side, {}).get(k, 0) or 0) for side in ("home", "away") for k in keys)


def _crossing(snaps: list[LiveSnapshot], keys: tuple[str, ...], line: float, after: datetime) -> LiveSnapshot | None:
    """Primeira foto depois do disparo em que o total passou da linha (com folga de quarto: vitória já garantida)."""
    for snap in snaps:
        if as_utc(snap.captured_at) > after and _count(snap, keys) > line + 0.25:
            return snap
    return None


def resolution(db: Session, alert: AlertEvent) -> Resolution | None:
    """Quando a entrada ficou decidida e por quê. None enquanto ainda não está decidida."""
    match = db.get(Match, alert.match_id)
    if match is None or alert.market is None:
        return None
    snaps = _corner_snapshots(db, alert.match_id)
    final = next((s for s in reversed(snaps) if s.status in ("FT", "AET", "PEN")), None)
    finished = match.status == "finished"
    end_at = as_utc(final.captured_at) if final is not None else None
    team = {"home": "{home}", "away": "{away}"}
    if alert.market.startswith("pre_"):
        if not finished:
            return None
        return Resolution(90, end_at, f"Fim do jogo: {match.home_goals} × {match.away_goals}.")
    if alert.market == "next_goal_side":
        goals = _goals_after(db, alert)
        if goals:
            g = goals[0]
            who = team.get(g.side, "?")
            return Resolution(
                g.minute, as_utc(g.seen_at), f"Gol de {who} aos {g.minute}'" + (f" ({g.player})." if g.player else ".")
            )
        return Resolution(90, end_at, "Fim do jogo sem mais gols.") if finished else None
    if alert.market == "next_corner_side":
        at = as_utc(alert.at)
        before = [s for s in snaps if as_utc(s.captured_at) <= at]
        if before:
            base = {side: int(before[-1].stats.get(side, {}).get("corners", 0) or 0) for side in ("home", "away")}
            for snap in snaps:
                if as_utc(snap.captured_at) <= at:
                    continue
                grew = [s for s in ("home", "away") if int(snap.stats.get(s, {}).get("corners", 0) or 0) > base[s]]
                if len(grew) == 2:
                    return Resolution(
                        snap.minute,
                        as_utc(snap.captured_at),
                        f"Escanteio dos dois times até os {snap.minute}' (devolvida).",
                    )
                if grew:
                    return Resolution(
                        snap.minute, as_utc(snap.captured_at), f"Escanteio de {team[grew[0]]} aos {snap.minute}'."
                    )
        return Resolution(90, end_at, "Fim do jogo sem mais escanteios (devolvida).") if finished else None
    if alert.market in HT_TARGETS and alert.line is not None:
        label = "gol" if alert.market == "goals_limit_ht" else "escanteio"

        def counted(s: LiveSnapshot) -> int:
            return s.home_goals + s.away_goals if label == "gol" else _count(s, ("corners",))

        # O lance só vale se ainda aparece na foto mais recente (intervalo ou último minuto do 1º tempo): gol anulado
        # pelo VAR tira o resultado da entrada (pedido do usuário, 19/12/2026).
        first_half = [s for s in snaps if s.status == "1H" and as_utc(s.captured_at) > as_utc(alert.at)]
        reference = halftime_snapshot(snaps) or (first_half[-1] if first_half else None)
        for snap in first_half:
            if reference is None or counted(reference) <= alert.line:
                break
            if counted(snap) > alert.line:
                goals = _goals_after(db, alert) if label == "gol" else []
                if goals and goals[0].minute <= snap.minute:  # o minuto do gol, não o da foto que o mostrou
                    g = goals[0]
                    return Resolution(g.minute, as_utc(g.seen_at), f"Saiu o gol aos {g.minute}': ganhou no 1º tempo.")
                return Resolution(
                    snap.minute, as_utc(snap.captured_at), f"Saiu o {label} aos {snap.minute}': ganhou no 1º tempo."
                )
        half = halftime_snapshot(snaps)
        if half is not None:
            # Sem foto do 1º tempo depois do lance (coleta parada), o intervalo ainda mostra se saiu.
            half_count = half.home_goals + half.away_goals if label == "gol" else _count(half, ("corners",))
            if half_count > alert.line:
                goals = _goals_after(db, alert) if label == "gol" else []
                if goals and goals[0].minute <= 45:
                    g = goals[0]
                    return Resolution(g.minute, as_utc(g.seen_at), f"Saiu o gol aos {g.minute}': ganhou no 1º tempo.")
                text = f"Saiu o {label} antes do intervalo: ganhou no 1º tempo."
                return Resolution(45, as_utc(half.captured_at), text)
            if (
                alert.market in ("corners_asian_ht", "corners_asian_main_ht")
                and _count(half, ("corners",)) == alert.line
            ):
                return Resolution(
                    45, as_utc(half.captured_at), f"Intervalo com {_br(alert.line)} escanteios: devolvida."
                )
            return Resolution(45, as_utc(half.captured_at), f"Intervalo sem mais {label}s.")
        if label == "gol" and (goals_ht := _goals_at_halftime(db, match, snaps)) is not None:
            return Resolution(45, end_at, f"Intervalo com {goals_ht} gol(s), pelos eventos (a coleta parou antes).")
        return None
    if alert.market == "corner_race" and alert.line is not None:
        n = int(alert.line)
        for snap in snaps:
            reached = [s for s in ("home", "away") if int(snap.stats.get(s, {}).get("corners", 0) or 0) >= n]
            if len(reached) == 2:
                return Resolution(
                    snap.minute,
                    as_utc(snap.captured_at),
                    f"Os dois chegaram a {n} escanteios até os {snap.minute}' (devolvida).",
                )
            if reached:
                return Resolution(
                    snap.minute,
                    as_utc(snap.captured_at),
                    f"{team[reached[0]]} chegou a {n} escanteios aos {snap.minute}'.",
                )
        return Resolution(90, end_at, f"Ninguém chegou a {n} escanteios.") if finished else None
    if alert.market in ("goals_limit_ft", "corners_limit_ft", "corners_asian_next", "corners_asian_main") and (
        alert.line is not None
    ):
        is_goal = alert.market == "goals_limit_ft"
        for snap in snaps:
            if as_utc(snap.captured_at) <= as_utc(alert.at):
                continue
            count = snap.home_goals + snap.away_goals if is_goal else _count(snap, ("corners",))
            if count > alert.line + 0.25:
                what = "gol" if is_goal else "escanteio"
                return Resolution(
                    snap.minute,
                    as_utc(snap.captured_at),
                    f"Saiu o {what} aos {snap.minute}': passou da linha {_br(alert.line)}.",
                )
        if finished:
            what = "gols" if is_goal else "escanteios"
            total = (
                (match.home_goals or 0) + (match.away_goals or 0)
                if is_goal
                else (_count(snaps[-1], ("corners",)) if snaps else 0)
            )
            return Resolution(90, end_at, f"Fim do jogo: {total} {what}, linha {_br(alert.line)}.")
        return None
    if alert.market == "cards_over_main" and alert.line is not None:
        events = _card_events(db, alert.match_id)
        running = 0
        for e in events:
            running += _card_value(e)
            if running > alert.line and (e.minute, e.extra) >= (alert.minute, 0):
                return Resolution(
                    e.minute,
                    as_utc(e.seen_at),
                    f"Cartão aos {e.minute}': {running} na conta da casa (amarelo 1, vermelho 2), "
                    f"passou da linha {_br(alert.line)}.",
                )
        if finished:
            total = card_points(events) if events else (_snapshot_card_points(snaps[-1]) if snaps else 0)
            return Resolution(
                90, end_at, f"Fim do jogo: {total} na conta da casa (amarelo 1, vermelho 2), linha {_br(alert.line)}."
            )
        return None
    keys_by_market = {
        "over_main": (("goals",), "gols"),
        "corners_over_main": (("corners",), "escanteios"),
    }
    if alert.market in keys_by_market and alert.line is not None:
        keys, label = keys_by_market[alert.market]
        if alert.market == "over_main":
            # Gols vêm do placar da foto, não das estatísticas.
            for snap in snaps:
                if (
                    as_utc(snap.captured_at) > as_utc(alert.at)
                    and snap.home_goals + snap.away_goals > alert.line + 0.25
                ):
                    total = snap.home_goals + snap.away_goals
                    return Resolution(
                        snap.minute,
                        as_utc(snap.captured_at),
                        f"{total}º gol aos {snap.minute}': passou da linha {_br(alert.line)}.",
                    )
            if finished:
                return Resolution(
                    90, end_at, f"Fim do jogo: {match.home_goals} × {match.away_goals}, linha {_br(alert.line)}."
                )
            return None
        crossed = _crossing(snaps, keys, alert.line, as_utc(alert.at))
        if crossed is not None:
            return Resolution(
                crossed.minute,
                as_utc(crossed.captured_at),
                f"{_count(crossed, keys)} {label} aos {crossed.minute}': passou da linha {_br(alert.line)}.",
            )
        if finished and snaps:
            return Resolution(90, end_at, f"Fim do jogo: {_count(snaps[-1], keys)} {label}, linha {_br(alert.line)}.")
    return None


# --- Força do time em foco no minuto do disparo (rank dos alertas, 19/12/2026) -------------------------------------


@dataclass(frozen=True)
class Strength:
    """Como o time em foco estava no disparo, só com as fotos até ali. Descritivo: não provou que acerta mais."""

    side: str | None  # sem time em foco: o lado mais forte no momento
    pressure: float  # índice de pressão 0–100 no minuto
    appm_10: float  # APPM próprio nos últimos 10 minutos
    shots_on_10: int
    xg_10: float


def strength(db: Session, alert: AlertEvent) -> Strength | None:
    snaps = [s for s in _corner_snapshots(db, alert.match_id) if as_utc(s.captured_at) <= as_utc(alert.at)]
    if not snaps:
        return None
    points = pressure.series(pressure.snapshot_points(snaps))
    last = snaps[-1]
    before = [s for s in snaps if s.minute <= last.minute - WINDOW]
    base = before[-1] if before else None

    def one(side: str) -> Strength:
        recent = live_insights.danger(last, side) - (live_insights.danger(base, side) if base is not None else 0.0)
        return Strength(
            side=side,
            pressure=round(getattr(points[-1], side), 1) if points else 0.0,
            appm_10=round(recent / WINDOW, 2),
            shots_on_10=int(_window_sum(snaps, side, "shots_on", last.minute)),
            xg_10=round(_window_sum(snaps, side, "xg", last.minute), 2),
        )

    if alert.side in ("home", "away"):
        return one(alert.side)
    return max((one("home"), one("away")), key=lambda s: (s.pressure, s.appm_10))


# --- Resultado guardado das entradas já decididas (telas com centenas de entradas) ---------------------------------

_DECIDED: dict[int, tuple[tuple[Any, ...], float, Resolution | None]] = {}
_FINGERPRINTS: ContextVar[dict[int, tuple[Any, ...]] | None] = ContextVar("_fingerprints", default=None)


def _match_fingerprint(db: Session, match_id: int) -> tuple[Any, ...]:
    """Tudo o que pode mudar o resultado de uma entrada do jogo: o jogo, as fotos, os eventos e o elenco gravados.
    Qualquer correção (foto final recuperada, eventos ressincronizados, placar do CSV) muda a impressão digital."""
    memo = _FINGERPRINTS.get()
    if memo is not None and match_id in memo:
        return memo[match_id]
    match = db.get(Match, match_id)
    snaps = db.execute(
        select(func.count(LiveSnapshot.id), func.max(LiveSnapshot.id), func.max(LiveSnapshot.captured_at)).where(
            LiveSnapshot.match_id == match_id
        )
    ).one()
    events = db.execute(
        select(func.count(LiveEvent.id), func.max(LiveEvent.id)).where(LiveEvent.match_id == match_id)
    ).one()
    players = db.execute(
        select(func.count(), func.max(LivePlayer.updated_at)).where(LivePlayer.match_id == match_id)
    ).one()
    fp = (
        None if match is None else (match.status, match.updated_at),
        tuple(snaps),
        tuple(events),
        tuple(players),
    )
    if memo is not None:
        memo[match_id] = fp
    return fp


def outcome(db: Session, alert: AlertEvent, with_resolution: bool = True) -> tuple[float | None, Resolution | None]:
    """Resultado (settle) e, se pedido, como foi decidida (resolution). Entrada decidida fica guardada em memória
    enquanto nada do jogo mudar; entrada pendente é sempre recalculada. Mesmo resultado de settle e resolution."""
    key = (
        _match_fingerprint(db, alert.match_id),
        alert.market,
        alert.line,
        alert.side,
        alert.odd,
        alert.minute,
        alert.at,
    )
    hit = _DECIDED.get(alert.id)
    if hit is not None and hit[0] == key and (hit[2] is not None or not with_resolution):
        return hit[1], hit[2]
    result = settle(db, alert)
    how = resolution(db, alert) if with_resolution and (result is not None or alert.odd is None) else None
    if result is not None:
        _DECIDED[alert.id] = (key, result, how)
    return result, how
