"""Configuração pré-registrada de um teste (regra 7).

Tudo o que define o teste fica congelado no pré-registro: modelo, ligas, temporadas de aquecimento e de avaliação,
mercados, regra de apostas e critérios de aprovação. O hash da configuração identifica o teste: mudar qualquer coisa
é um teste novo, que soma no N de tentativas. Os critérios e os limites de risco só podem ser apertados.
"""

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from intellisports.evaluation.controls import MarketModel, NoisyMarketModel
from intellisports.evaluation.engine import Model
from intellisports.evaluation.metrics import CLV_REFERENCES, Criteria
from intellisports.evaluation.staking import PRICE_SOURCES, BettingConfig
from intellisports.forecasting.conditions import PARAMS as CONDITION_PARAMS
from intellisports.forecasting.dixon_coles import DixonColesModel
from intellisports.forecasting.elo import EloModel
from intellisports.forecasting.meta import MetaModel
from intellisports.forecasting.table_context import TableContextModel
from intellisports.risk_limits import MAX_KELLY_FRACTION, MAX_ODDS, MAX_STAKE_FRACTION, MIN_ODDS, UserRiskLimits
from intellisports.services.leagues import ALL_LEAGUES, seasons_for
from intellisports.services.odds_math import DevigMethod

TrialKind = Literal["strategy", "model", "control"]
MODEL_NAMES = (
    "market", "market_noise", "elo", "dixon_coles", "table_context", "meta_logit", "team_goals", "sharp_reference",
    "conditions", "lineup_absences", "popular_teams",
)  # fmt: skip
MODEL_PARAMS: dict[str, set[str]] = {
    "market": {"bookmaker"},
    "market_noise": {"bookmaker", "noise", "seed"},
    "elo": {"k", "home_advantage", "season_regression"},
    "dixon_coles": {"xi", "window_days", "ridge"},
    "table_context": {"side"},
    "meta_logit": {"C", "refit_every", "min_train"},
    "team_goals": {"dispersion", "aux"},
    "sharp_reference": set(),
    "conditions": set(CONDITION_PARAMS),
    "lineup_absences": {"min_gap"},
    "popular_teams": set(),
}
CONTROL_ONLY_MODELS = {"market", "market_noise"}


class ModelSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Literal[
        "market", "market_noise", "elo", "dixon_coles", "table_context", "meta_logit", "team_goals", "sharp_reference",
        "conditions", "lineup_absences", "popular_teams",
    ]  # fmt: skip
    params: dict[str, Any] = Field(default_factory=dict)


class BettingSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    markets: list[Literal["1x2", "ou", "ah"]] = Field(default=["1x2"], min_length=1)
    price_source: str = "market_avg"
    rule: Literal["value", "pick", "favorite", "longshot", "home"] = "value"
    min_edge: float = Field(default=0.03, ge=0.0, lt=1.0)
    staking: Literal["flat", "kelly"] = "flat"
    stake_fraction: float = Field(default=MAX_STAKE_FRACTION, gt=0, le=MAX_STAKE_FRACTION)
    kelly_fraction: float = Field(default=MAX_KELLY_FRACTION, gt=0, le=MAX_KELLY_FRACTION)
    min_odds: float = Field(default=MIN_ODDS, ge=MIN_ODDS)
    max_odds: float = Field(default=MAX_ODDS, le=MAX_ODDS)
    price_phase: Literal["pre_closing", "closing"] = "pre_closing"

    @field_validator("price_source")
    @classmethod
    def _price_source(cls, value: str) -> str:
        if value not in PRICE_SOURCES:
            raise ValueError(f"Fonte de preço inválida. Use uma de: {', '.join(PRICE_SOURCES)}.")
        return value


class CriteriaSpec(BaseModel):
    """Os padrões são o mínimo. Só dá para exigir mais."""

    model_config = ConfigDict(extra="forbid")
    min_bets: int = Field(default=300, ge=300)
    clv_reference: str = "pinnacle"
    clv_max_p: float = Field(default=0.05, gt=0, le=0.05)
    min_dsr: float = Field(default=0.95, ge=0.95, lt=1)
    min_positive_seasons: float = Field(default=0.6, ge=0.6, le=1)
    primary: Literal["clv", "closing_edge"] = "clv"

    @field_validator("clv_reference")
    @classmethod
    def _reference(cls, value: str) -> str:
        if value not in CLV_REFERENCES:
            raise ValueError(f"Referência de CLV inválida. Use uma de: {', '.join(CLV_REFERENCES)}.")
        return value


class TrialConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: TrialKind
    model: ModelSpec
    leagues: list[str] = Field(min_length=1)
    warmup_seasons: list[str] = Field(default_factory=list)
    evaluation_seasons: list[str] = Field(min_length=1)
    betting: BettingSpec = Field(default_factory=BettingSpec)
    devig_method: DevigMethod = "proportional"
    criteria: CriteriaSpec = Field(default_factory=CriteriaSpec)

    @model_validator(mode="after")
    def _check(self) -> "TrialConfig":
        unknown = [league for league in self.leagues if league not in ALL_LEAGUES]
        if unknown:
            raise ValueError(f"Liga desconhecida: {', '.join(unknown)}.")
        valid = {season for league in self.leagues for season in seasons_for(ALL_LEAGUES[league])}
        bad = [s for s in self.warmup_seasons + self.evaluation_seasons if s not in valid]
        if bad:
            raise ValueError(f"Temporada fora do histórico: {', '.join(bad)}.")
        if set(self.warmup_seasons) & set(self.evaluation_seasons):
            raise ValueError("Uma temporada não pode ser de aquecimento e de avaliação ao mesmo tempo.")
        if self.warmup_seasons and max(self.warmup_seasons) >= min(self.evaluation_seasons):
            raise ValueError("O aquecimento precisa vir antes das temporadas avaliadas (split temporal).")
        if self.model.name in CONTROL_ONLY_MODELS and self.kind != "control":
            raise ValueError("Os modelos de mercado servem só como controle.")
        if self.model.name not in CONTROL_ONLY_MODELS and self.kind == "control":
            # Senão bastaria chamar um modelo de verdade de "controle" para ele não contar no N.
            raise ValueError("Um modelo de verdade não pode ser registrado como controle: ele conta no N.")
        unknown_params = set(self.model.params) - MODEL_PARAMS[self.model.name]
        if unknown_params:
            raise ValueError(f"Parâmetro desconhecido para o modelo: {', '.join(sorted(unknown_params))}.")
        # Apostando no próprio fechamento, o CLV é a margem por construção: o critério tem de ser vencer o fechamento.
        # E o inverso não vale: com preço de sexta, o critério continua sendo o CLV (não dá para trocá-lo por outro).
        if (self.betting.price_phase == "closing") != (self.criteria.primary == "closing_edge"):
            raise ValueError("Aposta no fechamento usa o critério 'closing_edge'; aposta no pré-fechamento usa o CLV.")
        if self.betting.min_odds >= self.betting.max_odds:
            raise ValueError("A odd mínima precisa ser menor que a máxima.")
        return self

    def config_hash(self) -> str:
        canonical = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()

    def betting_config(self) -> BettingConfig:
        b = self.betting
        limits = UserRiskLimits(
            stake_fraction=b.stake_fraction, kelly_fraction=b.kelly_fraction, min_odds=b.min_odds, max_odds=b.max_odds
        )
        return BettingConfig(tuple(b.markets), b.price_source, b.rule, b.min_edge, b.staking, limits, b.price_phase)

    def criteria_config(self) -> Criteria:
        return Criteria(**self.criteria.model_dump())


def build_model(spec: ModelSpec, method: DevigMethod) -> Model:
    if spec.name == "elo":
        return EloModel(**spec.params)
    if spec.name == "dixon_coles":
        return DixonColesModel(**spec.params)
    if spec.name == "table_context":
        return TableContextModel(**spec.params)
    if spec.name == "meta_logit":
        return MetaModel(**spec.params)
    if spec.name == "conditions":
        from intellisports.forecasting.conditions import ConditionsModel  # tardia: usa o Avaliador

        return ConditionsModel(**spec.params)
    if spec.name == "lineup_absences":
        from intellisports.forecasting.lineups import LineupModel

        return LineupModel(**spec.params)
    if spec.name == "popular_teams":
        from intellisports.forecasting.popular_teams import PopularTeamsModel

        return PopularTeamsModel()
    if spec.name == "sharp_reference":
        # A chance justa da Pinnacle de sexta como "modelo": não é controle (soma no N), porque a regra de aposta
        # contra outras casas é uma estratégia de verdade (a casa lenta que demora a copiar a Pinnacle).
        return MarketModel(bookmaker="pinnacle", method=method)
    if spec.name == "team_goals":
        from intellisports.forecasting.team_goals import TeamGoalsModel  # tardia: usa o Avaliador

        return TeamGoalsModel(**spec.params)
    params = {"method": method, **spec.params}
    if spec.name == "market":
        return MarketModel(**params)
    return NoisyMarketModel(**params)
