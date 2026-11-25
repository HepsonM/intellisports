"""Trilha do onboarding "Começando do Zero" (9 passos do CLAUDE.md)."""

from dataclasses import dataclass

from intellisports.services.connections import ANTHROPIC, DATA_PROVIDERS

# Atualizar ao concluir cada fase: libera os passos e as integrações correspondentes.
CURRENT_PHASE = 7
# Passo 5 só é concluído com ao menos uma fonte de dados testada e conectada.
DATA_SOURCES_STEP = 5
# Passos que exigem uma integração específica testada e conectada.
CONNECTION_STEPS: dict[int, frozenset[str]] = {
    DATA_SOURCES_STEP: DATA_PROVIDERS,
    6: frozenset({ANTHROPIC}),
}


@dataclass(frozen=True)
class Step:
    id: int
    title: str
    phase: int

    @property
    def available(self) -> bool:
        return self.phase <= CURRENT_PHASE


STEPS = (
    Step(1, "Conceitos mínimos", 1),
    Step(2, "Por que a maioria perde", 1),
    Step(3, "A lei no Brasil", 1),
    Step(4, "Banca e Kelly fracionado", 1),
    Step(5, "Conectar fontes de dados", 1),
    Step(6, "Chave da API do Claude", 1),
    Step(7, "Primeiro backtest guiado", 3),
    Step(8, "Primeira aposta no papel", 5),
    Step(9, "Ao vivo: pressão e alertas", 7),
)
STEPS_BY_ID = {step.id: step for step in STEPS}
