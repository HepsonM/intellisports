"""Catálogo de integrações e teste das conexões.

Só fontes de **dados** entram aqui, mais o aviso pessoal no WhatsApp (Stevo, 26/12/2026), que só envia mensagens ao
próprio usuário. Nenhuma integração com casas de apostas ou exchanges: além da regra de banca fictícia, a MP
1.394/2026 proíbe as apostas de quota fixa no Brasil (docs/fase-0-fundamentos.md). Nada de publicar sinais (regra 10):
o destino do WhatsApp é o número do usuário ou um grupo só dele.
"""

import re
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field

import anthropic

from intellisports.services.http import HttpNetworkError, HttpResponse, get_json

FOOTBALL_DATA_ORG = "football_data_org"
THE_ODDS_API = "the_odds_api"
ODDSPAPI = "oddspapi"
API_FOOTBALL = "api_football"
SPORTMONKS = "sportmonks"
ANTHROPIC = "anthropic"
STEVO = "stevo"
STEVO_BASE_URL = "https://openapi.stevo.chat/v1"
DATA_PROVIDERS = frozenset({FOOTBALL_DATA_ORG, THE_ODDS_API, ODDSPAPI, API_FOOTBALL, SPORTMONKS})

# O teste usa o modelo mais barato e poucos tokens: custa uma fração de centavo.
ANTHROPIC_TEST_MODEL = "claude-haiku-5-5"
_ANTHROPIC_TIMEOUT_SECONDS = 20

STATUS_CONNECTED = "connected"
STATUS_ERROR = "error"
STATUS_NOT_TESTED = "not_tested"
STATUS_NOT_CONFIGURED = "not_configured"

FUTURE_PHASE = 99

# Códigos das 5 ligas em cada fonte.
FOOTBALL_DATA_ORG_LEAGUES = {
    "PL": "Premier League",
    "SA": "Serie A",
    "PD": "La Liga",
    "BL1": "Bundesliga",
    "BSA": "Brasileirão",
}
# IDs das ligas na Sportmonks (v3).
SPORTMONKS_LEAGUES = {
    "8": "Premier League",
    "384": "Serie A",
    "564": "La Liga",
    "82": "Bundesliga",
    "648": "Brasileirão",
    "2": "Champions League",
}
THE_ODDS_API_LEAGUES = {
    "soccer_epl": "Premier League",
    "soccer_italy_serie_a": "Serie A",
    "soccer_spain_la_liga": "La Liga",
    "soccer_germany_bundesliga": "Bundesliga",
    "soccer_brazil_campeonato": "Brasileirão",
}

_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
_ANTHROPIC_KEY_PATTERN = re.compile(r"^sk-ant-[A-Za-z0-9_-]{20,250}$")
_STEVO_KEY_PATTERN = re.compile(r"^stevo_sk_[A-Za-z0-9_-]{8,200}$")
_UUID_PATTERN = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
# Destino: telefone com DDI e DDD (só dígitos) ou o id de um grupo do WhatsApp.
_STEVO_TO_PATTERN = re.compile(r"^(\d{10,15}|\d{10,30}(-\d{6,15})?@g\.us)$")


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    description: str
    fields: tuple[str, ...]
    available_phase: int
    # Teste de conexão disponível? Todo teste usa um endpoint que não gasta a cota da fonte.
    testable: bool = True
    notice: str | None = None


PROVIDERS: dict[str, Provider] = {
    provider.id: provider
    for provider in (
        Provider(
            FOOTBALL_DATA_ORG,
            "football-data.org",
            "Calendário, resultados e tabela das 5 ligas (plano grátis: 10 requisições por minuto, placar com atraso).",
            ("api_token",),
            1,
        ),
        Provider(
            THE_ODDS_API,
            "The Odds API",
            "Odds atuais de várias casas, inclusive Pinnacle e Betfair Exchange (plano grátis: 500 créditos por mês).",
            ("api_key",),
            1,
            notice="O teste usa a lista de esportes, que não gasta créditos.",
        ),
        Provider(
            ODDSPAPI,
            "OddsPapi",
            "Histórico de odds da Pinnacle desde 13/01/2026, com o fechamento (plano grátis: 250 requisições por mês).",
            ("api_key",),
            1,
            notice="O teste consulta a conta, que não gasta a cota mensal.",
        ),
        Provider(
            API_FOOTBALL,
            "API-Football (API-Sports)",
            "Ao vivo, eventos, escalações, lesões e estatísticas (escanteios, cartões) das 5 ligas. Plano grátis: 100 "
            "requisições por dia e só temporadas antigas; a temporada atual exige o Pro (US$ 16/mês, sem renovação "
            "automática).",
            ("api_key",),
            6,
            notice="O teste consulta o status da conta, que não gasta a cota diária.",
        ),
        Provider(
            SPORTMONKS,
            "Sportmonks",
            "Ao vivo quase em tempo real, ataques perigosos, xG por time e jogador, escalações e Pressure Index "
            "(complemento pago). Plano grátis permanente: só Dinamarca e Escócia. Starter: 5 ligas a escolher, "
            "€ 29/mês, com renovação automática.",
            ("api_token",),
            7,
            notice="O teste lista as ligas do seu plano (1 requisição de 3.000 por hora).",
        ),
        Provider(ANTHROPIC, "API do Claude", "Agentes de Notícias e Professor (Fase 6).", ("api_key",), 1),
        Provider(
            STEVO,
            "WhatsApp (Stevo)",
            "Aviso pessoal no seu WhatsApp: cada entrada ao vivo, do Diário e das múltiplas, e o resultado. Só para "
            "você (seu número ou um grupo só seu): publicar sinais é proibido (regra 10). Use uma chave só deste "
            "sistema, com as permissões messages:send e instances:read e só a sua instância.",
            ("api_key", "instance_id", "to"),
            1,
            notice="O teste consulta a conexão da instância; não envia mensagem.",
        ),
    )
}

_ERROR_MESSAGES = {
    "invalid_key": "A fonte recusou a chave. Confira se ela foi copiada por inteiro, sem espaços.",
    "rate_limited": "Limite de requisições atingido. Aguarde alguns minutos e teste de novo.",
    "quota_exhausted": "A cota do mês acabou. Ela é renovada no próximo ciclo do plano.",
    "network": "Não foi possível falar com a fonte. Verifique a internet e tente de novo.",
    "unexpected_response": "A fonte respondeu num formato inesperado. Tente de novo em alguns minutos.",
    "unknown": "A fonte devolveu um erro inesperado. Tente de novo em alguns minutos.",
    "anthropic_invalid_key": (
        "A Anthropic recusou a chave. Confira se ela foi copiada por inteiro (começa com sk-ant-) "
        "e se não foi apagada no console."
    ),
    "anthropic_no_credits": (
        "A chave é válida, mas a conta está sem créditos ou atingiu o limite de gastos. "
        "Adicione créditos ou ajuste o limite em Settings > Billing / Limits no console."
    ),
    "anthropic_permission": "A chave não tem permissão para usar este modelo. Confira o workspace da chave.",
    "anthropic_rate_limited": "Muitas requisições em pouco tempo. Aguarde um minuto e teste de novo.",
    "anthropic_overloaded": "A API do Claude está sobrecarregada ou instável agora. Tente de novo em alguns minutos.",
    "anthropic_network": "Não foi possível falar com a API do Claude. Verifique a internet e tente de novo.",
    "anthropic_unknown": "A API do Claude devolveu um erro inesperado. Tente de novo em alguns minutos.",
}


@dataclass(frozen=True)
class ConnectionResult:
    ok: bool
    code: str
    message: str
    # Fatos mostrados na tela após o teste (rótulo -> valor), sem nenhum dado sensível.
    facts: dict[str, str] = field(default_factory=dict)


def failure(code: str) -> ConnectionResult:
    return ConnectionResult(ok=False, code=code, message=_ERROR_MESSAGES[code])


def validate_fields(provider: Provider, values: dict[str, str]) -> None:
    if set(values) != set(provider.fields) or not all(value.strip() for value in values.values()):
        raise ValueError("Preencha todos os campos desta integração.")
    if provider.id == ANTHROPIC:
        if not _ANTHROPIC_KEY_PATTERN.fullmatch(values["api_key"]):
            raise ValueError("Formato inválido: a chave da Anthropic começa com sk-ant- e não tem espaços.")
    elif provider.id == STEVO:
        if not _STEVO_KEY_PATTERN.fullmatch(values["api_key"]):
            raise ValueError("Formato inválido: a chave da Stevo começa com stevo_sk_ e não tem espaços.")
        if not _UUID_PATTERN.fullmatch(values["instance_id"]):
            raise ValueError("O ID da instância é o código da instância na Stevo (ex.: 3f2a…-…), não o nome.")
        if not _STEVO_TO_PATTERN.fullmatch(values["to"]):
            raise ValueError(
                "Destino: seu número só com dígitos, com DDI e DDD (ex.: 5511999999999), ou o id do grupo."
            )
    elif not all(_TOKEN_PATTERN.fullmatch(value) for value in values.values()):
        raise ValueError("Formato inválido: a chave tem só letras, números, hífen ou sublinhado, sem espaços.")


def _http_failure(response: HttpResponse) -> ConnectionResult:
    if response.status in (400, 401, 403):
        return failure("invalid_key")
    if response.status == 429:
        return failure("rate_limited")
    return failure("unknown")


def _league_coverage(found: set[str], expected: dict[str, str]) -> str:
    present = [name for code, name in expected.items() if code in found]
    missing = [name for code, name in expected.items() if code not in found]
    text = f"{len(present)} de {len(expected)}"
    return f"{text} (faltam: {', '.join(missing)})" if missing else text


def test_football_data_org(token: str, fetch: Callable[..., HttpResponse] = get_json) -> ConnectionResult:
    try:
        response = fetch("https://api.football-data.org/v4/competitions", headers={"X-Auth-Token": token})
    except HttpNetworkError:
        return failure("network")
    if response.status != 200:
        return _http_failure(response)
    competitions = response.body.get("competitions") if isinstance(response.body, dict) else None
    if not isinstance(competitions, list):
        return failure("unexpected_response")
    codes = {str(item.get("code")) for item in competitions if isinstance(item, dict)}
    facts = {"Ligas do projeto disponíveis": _league_coverage(codes, FOOTBALL_DATA_ORG_LEAGUES)}
    if "x-requests-available-minute" in response.headers:
        facts["Requisições restantes neste minuto"] = response.headers["x-requests-available-minute"]
    return ConnectionResult(ok=True, code="ok", message="Token validado.", facts=facts)


def test_the_odds_api(api_key: str, fetch: Callable[..., HttpResponse] = get_json) -> ConnectionResult:
    """A lista de esportes não gasta créditos da cota mensal."""
    url = "https://api.the-odds-api.com/v4/sports?" + urllib.parse.urlencode({"apiKey": api_key})
    try:
        response = fetch(url)
    except HttpNetworkError:
        return failure("network")
    if response.status != 200:
        if response.status == 429 and "quota" in str(response.body).lower():
            return failure("quota_exhausted")
        return _http_failure(response)
    if not isinstance(response.body, list):
        return failure("unexpected_response")
    keys = {str(item.get("key")) for item in response.body if isinstance(item, dict)}
    facts = {"Ligas do projeto com odds abertas agora": _league_coverage(keys, THE_ODDS_API_LEAGUES)}
    if "x-requests-remaining" in response.headers:
        facts["Créditos restantes no mês"] = response.headers["x-requests-remaining"]
    if "x-requests-used" in response.headers:
        facts["Créditos usados no mês"] = response.headers["x-requests-used"]
    return ConnectionResult(ok=True, code="ok", message="Chave validada.", facts=facts)


def test_oddspapi(api_key: str, fetch: Callable[..., HttpResponse] = get_json) -> ConnectionResult:
    """`/v4/account` não gasta cota. A resposta traz a própria chave: só os contadores saem daqui."""
    url = "https://api.oddspapi.io/v4/account?" + urllib.parse.urlencode({"apiKey": api_key})
    try:
        response = fetch(url)
    except HttpNetworkError:
        return failure("network")
    if response.status == 429 and "REQUEST_LIMIT_EXCEEDED" in str(response.body):
        return failure("quota_exhausted")
    if response.status != 200:
        return _http_failure(response)
    subscriptions = response.body.get("subscriptions") if isinstance(response.body, dict) else None
    if not isinstance(subscriptions, list) or not subscriptions or not isinstance(subscriptions[0], dict):
        return failure("unexpected_response")
    plan = next((s for s in subscriptions if isinstance(s, dict) and s.get("is_active")), subscriptions[0])
    facts = {"Requisições usadas no mês": f"{plan.get('request_count', '?')} de {plan.get('request_limit', '?')}"}
    bookmakers = plan.get("bookmakers")
    if isinstance(bookmakers, dict):
        facts["Pinnacle disponível"] = "sim" if "pinnacle" in bookmakers else "não"
    return ConnectionResult(ok=True, code="ok", message="Chave validada.", facts=facts)


def test_api_football(api_key: str, fetch: Callable[..., HttpResponse] = get_json) -> ConnectionResult:
    """`/status` não gasta a cota. A resposta traz o e-mail da conta: só o plano e os contadores saem daqui."""
    try:
        response = fetch("https://v3.football.api-sports.io/status", headers={"x-apisports-key": api_key})
    except HttpNetworkError:
        return failure("network")
    if response.status != 200:
        return _http_failure(response)
    body = response.body if isinstance(response.body, dict) else {}
    errors = body.get("errors")
    if errors:  # a API responde 200 com {"errors": {"token": "..."}} quando a chave é inválida
        text = str(errors).lower()
        return failure("invalid_key" if "token" in text or "key" in text else "unknown")
    status = body.get("response")
    if not isinstance(status, dict):
        return failure("unexpected_response")
    raw_subscription, raw_requests = status.get("subscription"), status.get("requests")
    subscription: dict[str, object] = raw_subscription if isinstance(raw_subscription, dict) else {}
    requests: dict[str, object] = raw_requests if isinstance(raw_requests, dict) else {}
    facts = {
        "Plano": str(subscription.get("plan", "?")),
        "Requisições hoje": f"{requests.get('current', '?')} de {requests.get('limit_day', '?')}",
    }
    if subscription.get("end"):
        facts["Assinatura até"] = str(subscription.get("end"))[:10]
    return ConnectionResult(ok=True, code="ok", message="Chave validada.", facts=facts)


def test_sportmonks(token: str, fetch: Callable[..., HttpResponse] = get_json) -> ConnectionResult:
    """Lista as ligas que o plano dá acesso. O token vai no cabeçalho, nunca na URL (que pode parar em log)."""
    try:
        response = fetch("https://api.sportmonks.com/v3/football/leagues?per_page=50", headers={"Authorization": token})
    except HttpNetworkError:
        return failure("network")
    if response.status != 200:
        return _http_failure(response)
    body = response.body if isinstance(response.body, dict) else {}
    leagues = body.get("data")
    if not isinstance(leagues, list):
        return failure("unexpected_response")
    ids = {str(item.get("id")) for item in leagues if isinstance(item, dict)}
    names = sorted(str(item.get("name")) for item in leagues if isinstance(item, dict))
    facts = {
        "Ligas no plano": ", ".join(names[:8]) + (f" e mais {len(names) - 8}" if len(names) > 8 else "") or "nenhuma",
        "Ligas do projeto disponíveis": _league_coverage(ids, SPORTMONKS_LEAGUES),
    }
    rate = body.get("rate_limit")
    if isinstance(rate, dict) and rate.get("remaining") is not None:
        facts["Requisições restantes nesta hora (ligas)"] = str(rate.get("remaining"))
    return ConnectionResult(ok=True, code="ok", message="Token validado.", facts=facts)


def classify_anthropic_error(error: Exception) -> str:
    """Traduz o erro do SDK da Anthropic em um código. O texto original nunca chega à tela nem aos logs."""
    if isinstance(error, anthropic.AuthenticationError):
        return "anthropic_invalid_key"
    if isinstance(error, anthropic.PermissionDeniedError):
        return "anthropic_permission"
    # O limite de gastos estourado chega como subclasse de RateLimitError: precisa vir antes.
    if isinstance(error, anthropic.EnforcedSpendLimitReachedError):
        return "anthropic_no_credits"
    if isinstance(error, anthropic.BadRequestError):
        text = str(error).lower()
        return "anthropic_no_credits" if "credit" in text or "limit" in text else "anthropic_unknown"
    if isinstance(error, anthropic.RateLimitError):
        return "anthropic_rate_limited"
    if isinstance(error, anthropic.InternalServerError):
        return "anthropic_overloaded"
    if isinstance(error, anthropic.APIConnectionError):  # inclui timeout
        return "anthropic_network"
    return "anthropic_unknown"


def test_anthropic(api_key: str) -> ConnectionResult:
    """Faz uma pergunta mínima ao modelo mais barato: confirma a chave e o saldo de créditos."""
    try:
        client = anthropic.Anthropic(api_key=api_key, timeout=_ANTHROPIC_TIMEOUT_SECONDS, max_retries=0)
        message = client.messages.create(
            model=ANTHROPIC_TEST_MODEL,
            max_tokens=30,
            messages=[{"role": "user", "content": "Responda só com uma frase curta em português: conexão ok."}],
        )
    except anthropic.AnthropicError as error:
        return failure(classify_anthropic_error(error))
    reply = " ".join(block.text for block in message.content if block.type == "text").strip()
    facts = {"Modelo usado no teste": ANTHROPIC_TEST_MODEL}
    if reply:
        facts["Resposta"] = reply[:200]
    return ConnectionResult(ok=True, code="ok", message="Chave validada.", facts=facts)


def test_stevo(values: dict[str, str], fetch: Callable[..., HttpResponse] = get_json) -> ConnectionResult:
    """Estado da conexão da instância (`GET /instances/{id}/connection`): não envia mensagem. O número da instância
    não sai daqui (só se está conectada)."""
    url = f"{STEVO_BASE_URL}/instances/{urllib.parse.quote(values['instance_id'])}/connection"
    try:
        response = fetch(url, headers={"Authorization": f"Bearer {values['api_key']}"})
    except HttpNetworkError:
        return failure("network")
    if response.status == 404:
        return ConnectionResult(ok=False, code="unknown", message="A Stevo não achou essa instância para esta chave.")
    if response.status == 409:
        return ConnectionResult(
            ok=False, code="unknown", message="A instância ainda não tem WhatsApp conectado: leia o QR Code na Stevo."
        )
    if response.status != 200:
        return _http_failure(response)
    data = response.body.get("data") if isinstance(response.body, dict) else None
    if not isinstance(data, dict):
        return failure("unexpected_response")
    connected = bool(data.get("connected")) and data.get("logged_in") is not False
    facts = {
        "Instância": str(data.get("name") or "?"),
        "Motor": "API não oficial (QR Code)" if data.get("engine") == "smv2" else "API Oficial (Meta)",
        "WhatsApp conectado": "sim" if connected else "não",
    }
    if "x-ratelimit-remaining" in response.headers:
        facts["Requisições restantes neste minuto"] = response.headers["x-ratelimit-remaining"]
    if not connected:
        return ConnectionResult(
            ok=False,
            code="unknown",
            message="Chave aceita, mas o WhatsApp da instância está desconectado.",
            facts=facts,
        )
    return ConnectionResult(ok=True, code="ok", message="Instância conectada.", facts=facts)


def run_test(provider_id: str, values: dict[str, str]) -> ConnectionResult:
    if provider_id == FOOTBALL_DATA_ORG:
        return test_football_data_org(values["api_token"])
    if provider_id == THE_ODDS_API:
        return test_the_odds_api(values["api_key"])
    if provider_id == ODDSPAPI:
        return test_oddspapi(values["api_key"])
    if provider_id == API_FOOTBALL:
        return test_api_football(values["api_key"])
    if provider_id == SPORTMONKS:
        return test_sportmonks(values["api_token"])
    if provider_id == ANTHROPIC:
        return test_anthropic(values["api_key"])
    if provider_id == STEVO:
        return test_stevo(values)
    raise ValueError("Integração sem teste de conexão.")
