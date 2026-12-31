"""Fonte única das famílias de mercado e dos tipos de entrada (os nomes que a interface inteira usa).

Antes, cada tela tinha a sua lista (o frontend em `lib/lines.ts`, o diário em `prelive_journal.py`, as regras em
`alerts.TARGETS`). Aqui fica o mapa de toda chave de mercado do sistema para uma família, e a explicação curta de cada
tipo de entrada, servidos pela API (`/api/taxonomy`).
"""

from typing import Any

FAMILIES: dict[str, str] = {
    "resultado": "Resultado",
    "gols": "Gols",
    "escanteios": "Escanteios",
    "cartoes": "Cartões",
    "chutes": "Chutes",
}

# Chave de mercado → família. Linhas (`lines.MARKETS`), matriz dos dois times (`grid_lines.GRID_MARKETS`), apostas no
# papel (1x2, ou, ah), regras ao vivo (`alerts.TARGETS`) e o próximo gol do estudo da pressão.
MARKET_FAMILY: dict[str, str] = {
    # resultado
    "goals_1x2": "resultado",
    "goals_dc": "resultado",
    "goals_ah": "resultado",
    "1x2": "resultado",
    "ah": "resultado",
    # gols
    "goals_ou": "gols",
    "btts": "gols",
    "home_goals": "gols",
    "away_goals": "gols",
    "ou": "gols",
    "next_goal_side": "gols",
    "over_main": "gols",
    "goals_limit_ft": "gols",
    "goals_limit_ht": "gols",
    # escanteios
    "corners": "escanteios",
    "home_corners": "escanteios",
    "away_corners": "escanteios",
    "corners_ah": "escanteios",
    "corners_1x2": "escanteios",
    "next_corner_side": "escanteios",
    "corners_over_main": "escanteios",
    "corners_limit_ft": "escanteios",
    "corners_limit_ht": "escanteios",
    "corners_asian_next": "escanteios",
    "corners_asian_ht": "escanteios",
    "corners_asian_main": "escanteios",
    "corners_asian_main_ht": "escanteios",
    "corner_race": "escanteios",
    # cartões
    "cards": "cartoes",
    "home_cards": "cartoes",
    "away_cards": "cartoes",
    "cards_ah": "cartoes",
    "cards_over_main": "cartoes",
    # chutes
    "shots_on": "chutes",
}

# Famílias avisadas (WhatsApp e sininho). Decisão do usuário em 31/12/2026: escanteios e cartões seguem registrando
# entradas (regras ao vivo, Diário e múltiplas), sem aviso; só gols (Hack e múltiplas de gols) avisam.
ANNOUNCED_FAMILIES = frozenset({"gols"})


def announced(market: str | None) -> bool:
    """Entrada deste mercado é avisada (WhatsApp e sininho)?"""
    return MARKET_FAMILY.get(market or "") in ANNOUNCED_FAMILIES


def announced_multiple(family: str | None) -> bool:
    return MULTIPLE_FAMILY.get(family or "") in ANNOUNCED_FAMILIES


# Famílias das múltiplas (`services/multiples.FAMILIES`).
MULTIPLE_FAMILY = {
    "goals": "gols",
    "wins": "resultado",
    "corners": "escanteios",
    "team_scores": "gols",
    "over15": "gols",
    "over25": "gols",
    "value": "cartoes",  # as pernas vêm do Diário (hoje quase todas de cartões; também escanteios)
}
# Nome próprio quando a família da múltipla não basta para distinguir (as duas de gols).
MULTIPLE_LABEL = {
    "team_scores": "Time marca",
    "over15": "Gols no jogo",
    "over25": "Mais de 2,5 gols",
    "value": "Valor do Diário",
}

# Tipo de entrada: nome na interface e explicação em uma frase de leigo.
ENTRY_KINDS: dict[str, dict[str, Any]] = {
    "study": {
        "label": "Estudo",
        "about": "Regra escrita e trancada antes; o sistema aplica sozinho até juntar a amostra combinada. "
        "É a única que pode virar prova.",
        "bankroll": False,
    },
    "journal": {
        "label": "Diário",
        "about": "Quando o modelo vê diferença contra a casa antes do jogo, anota 1 unidade para aprender. "
        "Não é prova.",
        "bankroll": False,
    },
    "multiple": {
        "label": "Múltipla",
        "about": "Combinação de 2 ou 3 jogos próximos que paga acima da odd justa do modelo, anotada 70 min antes.",
        "bankroll": False,
    },
    "signal": {
        "label": "Aposta no papel",
        "about": "Aposta fictícia na banca, vinda de um modelo aprovado e liberada pelo Agente de Risco.",
        "bankroll": True,
    },
    "manual": {
        "label": "Palpite",
        "about": "Palpite seu, registrado à odd do momento com 1% da banca fictícia, para medir o seu próprio CLV.",
        "bankroll": True,
    },
    "rule": {
        "label": "Regra ao vivo",
        "about": "Alerta ao vivo: quando as condições da regra batem, anota 1 unidade à odd do minuto. Não é aposta "
        "no papel nem passa pelo Agente de Risco.",
        "bankroll": False,
    },
}

MOMENTS = {"pre": "Antes do jogo", "live": "Ao vivo"}


def family_of(market: str | None) -> str | None:
    return MARKET_FAMILY.get(market or "")


def taxonomy() -> dict[str, Any]:
    return {
        "families": [{"key": k, "label": v} for k, v in FAMILIES.items()],
        "kinds": [{"key": k, **v} for k, v in ENTRY_KINDS.items()],
        "moments": [{"key": k, "label": v} for k, v in MOMENTS.items()],
        "market_family": MARKET_FAMILY,
    }
