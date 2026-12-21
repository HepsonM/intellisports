"""Textos de leigo da seção Estudos (redesenho de 30/11/2026): a pergunta de cada estudo, por que importa e como será
julgado, e a lição de cada teste já feito. Ficam no código, fora dos protocolos lacrados: mudar um texto daqui não
mexe em nenhum registro nem no critério (que continua o do protocolo, com o lacre).
"""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from intellisports.evaluation import trials
from intellisports.models import AlertRule, Trial

# key do andamento (observation.progress) → pergunta, por que importa e como será julgado.
STUDY_TEXT: dict[str, dict[str, str]] = {
    "pressure_v2": {
        "question": "A pressão dos últimos minutos avisa o próximo gol melhor do que a força dos times?",
        "why": "É a base de qualquer alerta ao vivo: se a pressão não antecipa o gol, os alertas não têm porquê.",
        "judged_by": "Em 500 gols, quem marca deve ter mais pressão do que a força dos times previa, além da margem "
        "de erro.",
    },
    "pressure_odds": {
        "question": "Apostar no próximo gol de quem pressiona, à odd ao vivo, dá lucro?",
        "why": "Mesmo que a pressão avise o gol, a casa pode já ter ajustado a odd. Este estudo mede isso.",
        "judged_by": "Em 300 entradas à odd do minuto, lucro médio positivo e difícil de ser sorte (menos de 5%).",
    },
    "goal_signal": {
        "question": "Chutes, xG, escanteios e pressão dos últimos 10 minutos dizem quando o gol tende a sair?",
        "why": "Diz quais números do jogo realmente antecipam gol, além do minuto, do placar e da força dos times.",
        "judged_by": "O modelo, ajustado uma vez em 150 jogos, precisa errar menos que a base em 300 jogos novos.",
    },
    "early_corners": {
        "question": "Dá para prever escanteio nos 10 primeiros minutos melhor que a casa?",
        "why": "É um mercado de nicho, em que a casa pode errar mais.",
        "judged_by": "Calibração em 100 jogos; depois, em 300 jogos, lucro médio positivo e difícil de ser sorte.",
    },
    "line_value": {
        "question": "O modelo de cartões acha linhas em que a Pinnacle erra?",
        "why": "Cartões dependem muito do árbitro, que o modelo usa; a casa pode pesar menos isso.",
        "judged_by": "Em 300 entradas, lucro médio positivo e difícil de ser sorte, e preço melhor que o fechamento.",
    },
    "line_value_shots": {
        "question": "O modelo de chutes no gol acha linhas em que a Bet365 erra?",
        "why": "Mercado pouco olhado, com uma casa só no preço.",
        "judged_by": "Em 300 entradas, lucro médio positivo e difícil de ser sorte, e preço melhor que o fechamento.",
    },
    "line_value_team_corners": {
        "question": "O modelo de escanteios por time acha linhas em que a Pinnacle erra?",
        "why": "Escanteios por time foram os mais previsíveis no histórico (o modelo erra 8% menos que a média).",
        "judged_by": "Em 300 entradas, lucro médio positivo e difícil de ser sorte, e preço melhor que o fechamento.",
    },
    "clv_early": {
        "question": "Quando o modelo discorda da Pinnacle 24 a 48 h antes, o preço anda na direção dele?",
        "why": "Pegar preço melhor que o fechamento é o sinal mais rápido de vantagem real.",
        "judged_by": "Em 300 entradas, o preço anotado precisa ser melhor que o fechamento, além da margem de erro.",
    },
    "slow_book": {
        "question": "A casa comum demora a copiar a Pinnacle?",
        "why": "É o único efeito que já apareceu no histórico (preço melhor que o fechamento em 2023–2026).",
        "judged_by": "Em 300 entradas, o preço anotado precisa ser melhor que o fechamento, além da margem de erro.",
    },
    "player_shots": {
        "question": "O modelo de chutes do jogador acha linhas em que a Bet365 erra?",
        "why": "Os chutes foram o prop mais forte no histórico (o modelo erra 8% a 21% menos que a média da posição).",
        "judged_by": "Em 300 entradas, lucro médio positivo e difícil de ser sorte, e preço melhor que o fechamento.",
    },
    "user_method": {
        "question": "O histórico dos últimos 10 jogos acha linhas em que a casa erra?",
        "why": "O primeiro teste deu lucro em 100 entradas, mas pouco para descartar sorte. Este repete com 400.",
        "judged_by": "Em 400 entradas novas, acertar mais do que a casa previa e ter lucro difícil de ser sorte.",
    },
    "cards_journal": {
        "question": "O Diário de cartões acerta mais do que a casa previa?",
        "why": "Foi a única estratégia que o medidor de consistência mostrou acima da casa (56% contra 47%), mas com "
        "~18 estratégias medidas uma passar por acaso é esperado. Este repete com entradas novas e a regra congelada.",
        "judged_by": "Em 300 entradas novas decididas, acertar mais do que a casa previa, além da margem de erro, e "
        "lucro médio positivo.",
    },
    "popular": {
        "question": "Os times de grande torcida vencem mais do que a Pinnacle prevê?",
        "why": "No histórico de 2016 a 2026 o popular venceu 66,6% contra 63,7% previstos, mas isso foi visto depois "
        "de um teste que apostava contra eles. Este repete a pergunta em 2012–2016 e 2026/27, nunca olhados.",
        "judged_by": "Em 500 jogos ou mais, vencer mais do que a Pinnacle previa, além da margem de erro, e lucro "
        "médio positivo na odd da Pinnacle.",
    },
    "observation": {
        "question": "As apostas no papel e os seus palpites batem o fechamento?",
        "why": "É a observação de 91 dias combinada no início da Fase 9.",
        "judged_by": "Descritivo: relatório honesto a partir de 23/02/2027.",
    },
}

PHASES = {"jogos de ajuste": ("fitting", "Ajustando o modelo"), "jogos de calibração": ("calibrating", "Calibrando")}

# Lição de cada teste já feito, pelo começo do nome (uma frase de leigo).
LESSONS: list[tuple[str, str]] = [
    ("Controle 1", "O próprio mercado não acha aposta contra si mesmo: o motor está certo."),
    ("Controle 2", "Sempre no favorito perde o tamanho da margem, como esperado: o motor não inventa lucro."),
    ("Controle 3", "Sempre na zebra perde mais ainda: as zebras pagam pior que a chance real."),
    ("Controle 4", "Diferenças aleatórias contra o mercado perdem: discordar ao acaso não é vantagem."),
    ("Modelo 1", "O mercado já sabe o que a força dos times diz; discordar dele é escolher as piores apostas."),
    ("Modelo 2", "Um modelo clássico de gols também perde para o mercado: a mesma lição do Elo."),
    ("Modelo 3", "Juntando mercado e modelos, o resultado confia quase só no mercado: os modelos não acrescentam."),
    ("Modelo 4", "Modelo bem calibrado não é modelo com valor: o mercado de gols é mais preciso."),
    ("Modelo 5", "O viés do 'menos gols' não vinha da forma da distribuição, e sim de o modelo saber menos."),
    ("Estratégia 1", "Um padrão bonito visto depois (time motivado) não se confirmou no teste."),
    ("Estratégia 2", "No Brasileirão, o mesmo padrão ficou sem evidência: amostra pequena."),
    ("Estratégia 3", "Em 11 ligas novas o padrão sumiu: o exemplo clássico de achado por acaso."),
    (
        "Estratégia 4",
        "Preço melhor que o fechamento de verdade, mas não passou no desconto das muitas tentativas: "
        "virou estudo em jogos novos.",
    ),
    ("Estratégia 5", "O fechamento já embute a escalação confirmada: não sobra vantagem."),
]


def lesson(name: str) -> str | None:
    return next((text for prefix, text in LESSONS if name.startswith(prefix)), None)


def enrich(item: dict[str, Any]) -> dict[str, Any]:
    """Acrescenta ao andamento de um estudo os textos de leigo, a fase e a situação."""
    text = STUDY_TEXT.get(item["key"], {})
    phase, phase_label = PHASES.get(item.get("unit", ""), ("collecting", "Coletando"))
    if item.get("ready") and item.get("verdict"):
        status = "ready"
        status_label = {"approved": "Aprovado", "rejected": "Reprovado", "inconclusive": "Inconclusivo"}.get(
            item["verdict"], "Resposta pronta"
        )
    elif item.get("ready"):
        status, status_label = "ready", "Resposta pronta"
    elif item.get("late"):
        status, status_label = "late", "Atrasado: neste ritmo passa do prazo"
    else:
        status, status_label = phase, phase_label
    return {
        **item,
        "question_plain": text.get("question", item.get("name")),
        "why_plain": text.get("why"),
        "judged_by_plain": text.get("judged_by"),
        "status": status,
        "status_label": status_label,
        "detail_href": f"/estudos/estudo?k={item['key']}",
    }


def history(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    """O que já foi testado: os testes no histórico (com o veredito e a lição) e as regras ao vivo arquivadas."""
    items = []
    for t in db.scalars(select(Trial).where(Trial.user_id == user_id).order_by(Trial.registered_at)):
        run = trials.official_run(db, t.id)
        verdict = ((run.report or {}).get("verdict") or {}).get("status") if run else None
        items.append(
            {
                "id": str(t.id),
                "name": t.name,
                "kind": t.kind,
                "tested_at": t.registered_at.isoformat(),
                "verdict": verdict or ("controle" if t.kind == "control" else "sem resultado"),
                "counts_in_n": t.counts_in_n,
                "lesson": lesson(t.name),
                "href": f"/avaliacao/teste?id={t.id}",
            }
        )
    rules = db.scalars(select(AlertRule).where(AlertRule.user_id == user_id)).all()
    archived = [r for r in rules if not r.active]
    if archived:
        items.append(
            {
                "id": "rules",
                "name": f"Regras de alerta ao vivo ({len(archived)})",
                "kind": "rules",
                "tested_at": "2026-11-27T00:00:00+00:00",
                "verdict": "desligadas",
                "counts_in_n": True,
                "lesson": "Desligadas em 27/11 sem vantagem: o que aparecia era a margem da casa (~8% ao vivo).",
                "href": "/diario",
            }
        )
    return {"items": items, "trials_in_n": trials.trial_count(db, user_id), "breakdown": trials.trial_breakdown(
        db, user_id)}  # fmt: skip
