"""Chamadas ao Claude com orçamento mensal, custo registrado e saída em JSON validado.

Regra 3 do CLAUDE.md: o Claude não decide probabilidade, valor, mercado nem momento. Aqui ele só lê texto
(notícias) e escreve explicações a partir de números já calculados pelo código. Nada que sai daqui entra em modelo,
sinal ou no Agente de Risco.

Orçamento (definido pelo usuário; padrão US$ 10/mês):
- antes de cada chamada, o pior caso (entrada estimada + `max_tokens` inteiro como saída) precisa caber no que
  resta do mês (horário de Brasília). Se não couber, a chamada é recusada sem ir à API;
- depois, o custo real (tokens informados pela API, inclusive cache) é gravado em `llm_usage`.

Preços por milhão de tokens (tabela da documentação da Anthropic, cache de 03/11/2026; confirmar em
https://www.anthropic.com/pricing). O cache de 5 minutos cobra 1,25× a entrada para gravar e a leitura custa a
fração da tabela.
"""

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import anthropic
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from intellisports.config import Settings
from intellisports.models import LlmSettings, LlmUsage
from intellisports.services.connections import ANTHROPIC, classify_anthropic_error
from intellisports.services.credentials import MissingCredentialError, load_secret
from intellisports.services.risk import BRASILIA

DEFAULT_BUDGET_USD = 10.0
MAX_BUDGET_USD = 200.0
DEFAULT_MODEL = "claude-opus-5-5"


@dataclass(frozen=True)
class Price:
    label: str
    input: float  # US$ por milhão de tokens
    output: float
    cache_read: float

    @property
    def cache_write(self) -> float:
        return self.input * 1.25


PRICES: dict[str, Price] = {
    "claude-opus-5-5": Price("Claude Opus 5.5", 4.00, 20.00, 0.20),
    "claude-sonnet-5-5": Price("Claude Sonnet 5.5", 2.00, 10.00, 0.10),
    "claude-haiku-5-5": Price("Claude Haiku 5.5", 0.10, 0.50, 0.01),
}
# Modelos com fallback no servidor quando o classificador de segurança recusa (Haiku 5.5 não tem).
_FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5"}
_FALLBACK_BETA = "server-side-fallback-2026-07-01"
_TIMEOUT_SECONDS = 90
_CHARS_PER_TOKEN = 3.0  # estimativa conservadora para o teto (português e inglês ficam perto de 4)


class LlmError(Exception):
    """Falha controlada; `message` é seguro para a tela (nunca o texto da exceção externa)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


_MESSAGES = {
    "not_configured": "Cadastre a chave da API do Claude em Conexões.",
    "budget": "O orçamento do mês do Claude acabou (ou esta chamada poderia estourá-lo). Ajuste o teto em Notícias.",
    "refusal": "O Claude recusou este pedido. Nada foi gravado.",
    "truncated": "A resposta do Claude veio cortada. Tente de novo com menos itens.",
    "invalid_output": "O Claude respondeu fora do formato esperado. Nada foi gravado.",
    "anthropic_invalid_key": "A Anthropic recusou a chave. Confira em Conexões.",
    "anthropic_no_credits": "A conta da Anthropic está sem créditos ou atingiu o limite de gastos do console.",
    "anthropic_permission": "A chave não tem permissão para este modelo.",
    "anthropic_rate_limited": "Muitas chamadas em pouco tempo. Tente de novo em um minuto.",
    "anthropic_overloaded": "A API do Claude está sobrecarregada. Tente de novo em alguns minutos.",
    "anthropic_network": "Não foi possível falar com a API do Claude. Verifique a internet.",
    "anthropic_unknown": "A API do Claude devolveu um erro inesperado.",
}


def error(code: str) -> LlmError:
    return LlmError(code, _MESSAGES.get(code, _MESSAGES["anthropic_unknown"]))


def get_settings(db: Session, user_id: uuid.UUID) -> LlmSettings:
    settings = db.get(LlmSettings, user_id)
    if settings is None:
        settings = LlmSettings(
            user_id=user_id,
            monthly_budget_usd=DEFAULT_BUDGET_USD,
            news_model=DEFAULT_MODEL,
            professor_model=DEFAULT_MODEL,
        )
        db.add(settings)
        db.commit()
    return settings


def month_start(now: datetime) -> datetime:
    return now.astimezone(BRASILIA).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def month_spent(db: Session, user_id: uuid.UUID, now: datetime) -> float:
    return float(
        db.scalar(
            select(func.coalesce(func.sum(LlmUsage.cost_usd), 0.0)).where(
                LlmUsage.user_id == user_id, LlmUsage.at >= month_start(now)
            )
        )
        or 0.0
    )


def cost_usd(model: str, usage: Any) -> float:
    price = PRICES.get(model) or PRICES[DEFAULT_MODEL]
    tokens = {
        "input": getattr(usage, "input_tokens", 0) or 0,
        "output": getattr(usage, "output_tokens", 0) or 0,
        "write": getattr(usage, "cache_creation_input_tokens", 0) or 0,
        "read": getattr(usage, "cache_read_input_tokens", 0) or 0,
    }
    return (
        tokens["input"] * price.input
        + tokens["output"] * price.output
        + tokens["write"] * price.cache_write
        + tokens["read"] * price.cache_read
    ) / 1_000_000


def worst_case_usd(model: str, prompt_chars: int, max_tokens: int) -> float:
    price = PRICES.get(model) or PRICES[DEFAULT_MODEL]
    estimated_input = prompt_chars / _CHARS_PER_TOKEN
    return (estimated_input * price.cache_write + max_tokens * price.output) / 1_000_000


def _client_factory(api_key: str) -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=api_key, timeout=_TIMEOUT_SECONDS, max_retries=2)


@dataclass(frozen=True)
class LlmResult:
    data: Any
    model: str
    cost_usd: float


def ask_json[T: BaseModel](
    db: Session,
    app_settings: Settings,
    user_id: uuid.UUID,
    purpose: str,
    model: str,
    system: str,
    user_content: str,
    schema: type[T],
    now: datetime,
    max_tokens: int = 8000,
    effort: str = "low",
    client_factory: Callable[[str], Any] = _client_factory,
) -> LlmResult:
    """Uma chamada com saída em JSON validado por `schema`. Grava o uso (também quando falha)."""
    if model not in PRICES:
        raise LlmError("invalid_model", "Modelo do Claude não suportado.")
    settings = get_settings(db, user_id)
    remaining = settings.monthly_budget_usd - month_spent(db, user_id, now)
    if worst_case_usd(model, len(system) + len(user_content), max_tokens) > remaining:
        raise error("budget")
    try:
        api_key = load_secret(db, app_settings, ANTHROPIC, user_id)
    except MissingCredentialError:
        raise error("not_configured") from None

    request: dict[str, Any] = {
        "model": model,
        "max_tokens": max_tokens,
        # O system é fixo por tipo de pedido: fica em cache entre chamadas próximas (leitura custa uma fração).
        "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        "messages": [{"role": "user", "content": user_content}],
        "output_config": {
            "effort": effort,
            "format": {"type": "json_schema", "schema": _strict_schema(schema)},
        },
    }
    if model in _FALLBACK_MODELS:
        request["betas"] = [_FALLBACK_BETA]
        request["fallbacks"] = "default"
    usage = LlmUsage(user_id=user_id, at=now, purpose=purpose, model=model)
    try:
        response = client_factory(api_key).beta.messages.create(**request)
    except anthropic.AnthropicError as exc:
        usage.ok, usage.error_code = False, classify_anthropic_error(exc)
        db.add(usage)
        db.commit()
        raise error(usage.error_code) from None

    served_by = str(getattr(response, "model", model) or model)
    usage.model = served_by if served_by in PRICES else model
    usage.input_tokens = response.usage.input_tokens or 0
    usage.output_tokens = response.usage.output_tokens or 0
    usage.cache_creation_tokens = response.usage.cache_creation_input_tokens or 0
    usage.cache_read_tokens = response.usage.cache_read_input_tokens or 0
    usage.cost_usd = cost_usd(usage.model, response.usage)
    failure = None
    data: Any = None
    if response.stop_reason == "refusal":
        failure = "refusal"
    elif response.stop_reason == "max_tokens":
        failure = "truncated"
    else:
        text = "".join(b.text for b in response.content if getattr(b, "type", "") == "text")
        try:
            data = schema.model_validate(json.loads(text))
        except (json.JSONDecodeError, ValidationError):
            failure = "invalid_output"
    usage.ok, usage.error_code = failure is None, failure
    db.add(usage)
    db.commit()
    if failure:
        raise error(failure)
    return LlmResult(data=data, model=usage.model, cost_usd=usage.cost_usd)


WEB_SEARCH_USD = 0.01  # US$ 10 por 1.000 buscas (tabela da Anthropic; confirmar em anthropic.com/pricing)
MAX_WEB_SEARCHES = 4
MAX_WEB_FETCHES = 3  # leitura de página: sem cobrança por uso, só os tokens lidos
# Teto de tokens por página lida. Sem ele, 3 páginas somaram 65 mil tokens (US$ 0,42 num jogo, com o Opus).
MAX_FETCH_TOKENS = 6000
MAX_CONTINUATIONS = 3
REPORT_TOOL = "registrar_fatos"
# Versões básicas (sem filtragem dinâmica por código): os resultados entram direto no contexto, como no chat. Testado
# em 23/11/2026: com a filtragem dinâmica, o Claude gastou as buscas ajustando o próprio código de filtro, leu só
# trechos de 300 caracteres e não registrou nada num jogo com desfalques noticiados.
_WEB_SEARCH_TYPE = dict.fromkeys(("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"), "web_search_20250305")
_WEB_FETCH_TYPE = dict.fromkeys(("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"), "web_fetch_20250910")
# Tokens que cada busca ou página lida costuma somar à entrada, para o pior caso do orçamento.
_SEARCH_RESULT_TOKENS = 15_000


def worst_case_research_usd(model: str, prompt_chars: int, max_tokens: int, max_searches: int) -> float:
    price = PRICES.get(model) or PRICES[DEFAULT_MODEL]
    searches = max_searches * (WEB_SEARCH_USD + _SEARCH_RESULT_TOKENS * price.input / 1_000_000)
    fetches = MAX_WEB_FETCHES * MAX_FETCH_TOKENS * price.cache_write / 1_000_000
    return worst_case_usd(model, prompt_chars, max_tokens) + searches + fetches


def research_json[T: BaseModel](
    db: Session,
    app_settings: Settings,
    user_id: uuid.UUID,
    purpose: str,
    model: str,
    system: str,
    user_content: str,
    schema: type[T],
    now: datetime,
    max_tokens: int = 16000,
    max_searches: int = MAX_WEB_SEARCHES,
    effort: str = "medium",
    client_factory: Callable[[str], Any] = _client_factory,
) -> LlmResult:
    """O Claude busca na web (ferramenta da Anthropic, como no chat) e registra os fatos numa ferramenta nossa.

    O nosso código não baixa nenhuma página: a busca e a leitura (`web_fetch`, só de links vindos da própria busca)
    são feitas pela Anthropic, que respeita o robots.txt dos sites. A saída vem pela ferramenta `registrar_fatos`
    (esquema estrito), porque a saída JSON forçada não combina com as citações da busca. Cada busca custa US$ 0,01
    além dos tokens; tudo entra no orçamento e em `llm_usage`.
    """
    if model not in PRICES:
        raise LlmError("invalid_model", "Modelo do Claude não suportado.")
    settings = get_settings(db, user_id)
    remaining = settings.monthly_budget_usd - month_spent(db, user_id, now)
    if worst_case_research_usd(model, len(system) + len(user_content), max_tokens, max_searches) > remaining:
        raise error("budget")
    try:
        api_key = load_secret(db, app_settings, ANTHROPIC, user_id)
    except MissingCredentialError:
        raise error("not_configured") from None

    tools: list[dict[str, Any]] = [
        {"type": _WEB_SEARCH_TYPE[model], "name": "web_search", "max_uses": max_searches},
        {
            "type": _WEB_FETCH_TYPE[model],
            "name": "web_fetch",
            "max_uses": MAX_WEB_FETCHES,
            "max_content_tokens": MAX_FETCH_TOKENS,
        },
        {
            "name": REPORT_TOOL,
            "description": "Registra os fatos encontrados. Chame uma única vez, no fim, com tudo o que encontrou.",
            "input_schema": _strict_schema(schema),
            "strict": True,
        },
    ]
    messages: list[dict[str, Any]] = [{"role": "user", "content": user_content}]
    base: dict[str, Any] = {
        "model": model,
        "max_tokens": max_tokens,
        "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        "tools": tools,
        "tool_choice": {"type": "auto"},  # forçar a ferramenta dá erro 400 nestes modelos
        "output_config": {"effort": effort},
    }
    if model in _FALLBACK_MODELS:
        base["betas"] = [_FALLBACK_BETA]
        base["fallbacks"] = "default"
    usage = LlmUsage(
        user_id=user_id,
        at=now,
        purpose=purpose,
        model=model,
        input_tokens=0,
        output_tokens=0,
        cache_creation_tokens=0,
        cache_read_tokens=0,
        cost_usd=0.0,
        web_searches=0,
    )
    client = client_factory(api_key)
    failure: str | None = None
    data: Any = None
    for _ in range(MAX_CONTINUATIONS + 1):
        try:
            response = client.beta.messages.create(**base, messages=messages)
        except anthropic.AnthropicError as exc:
            failure = classify_anthropic_error(exc)
            break
        served_by = str(getattr(response, "model", model) or model)
        usage.model = served_by if served_by in PRICES else model
        usage.input_tokens += response.usage.input_tokens or 0
        usage.output_tokens += response.usage.output_tokens or 0
        usage.cache_creation_tokens += response.usage.cache_creation_input_tokens or 0
        usage.cache_read_tokens += response.usage.cache_read_input_tokens or 0
        server = getattr(response.usage, "server_tool_use", None)
        searches = int(getattr(server, "web_search_requests", 0) or 0) if server else 0
        usage.web_searches += searches
        usage.cost_usd += cost_usd(usage.model, response.usage) + searches * WEB_SEARCH_USD
        if response.stop_reason == "pause_turn":
            # A busca ainda está rodando no servidor: reenviar a resposta parcial faz a API continuar de onde parou.
            messages = [messages[0], {"role": "assistant", "content": response.content}]
            continue
        if response.stop_reason == "refusal":
            failure = "refusal"
        elif response.stop_reason == "max_tokens":
            failure = "truncated"
        else:
            report = next(
                (b for b in response.content if getattr(b, "type", "") == "tool_use" and b.name == REPORT_TOOL), None
            )
            try:
                if report is None:
                    raise ValueError("sem relatório")
                raw = report.input if isinstance(report.input, dict) else json.loads(report.input)
                data = schema.model_validate(raw)
            except (ValueError, ValidationError):
                failure = "invalid_output"
        break
    else:
        failure = "truncated"
    usage.ok, usage.error_code = failure is None, failure
    db.add(usage)
    db.commit()
    if failure:
        raise error(failure)
    return LlmResult(data=data, model=usage.model, cost_usd=usage.cost_usd)


def _strict_schema(schema: type[BaseModel]) -> dict[str, Any]:
    """JSON Schema do Pydantic com `additionalProperties: false` em todo objeto (exigido pela saída estruturada)."""
    raw = schema.model_json_schema()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object":
                node.setdefault("additionalProperties", False)
                node["required"] = list(node.get("properties", {}))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(raw)
    return raw
