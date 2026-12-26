"""Cliente HTTP mínimo (biblioteca padrão) para as fontes de dados.

A URL pode conter a chave (a The Odds API usa `?apiKey=`), por isso ela nunca entra em logs, mensagens ou exceções
propagadas: quem chama recebe só o status e o corpo.
"""

import gzip
import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

USER_AGENT = "IntelliSports/0.1 (+uso pessoal, estudo)"
DEFAULT_TIMEOUT_SECONDS = 15


class HttpNetworkError(Exception):
    """Falha de rede (DNS, conexão, timeout). Sem detalhes, para não vazar a URL."""


@dataclass(frozen=True)
class HttpResponse:
    status: int
    body: Any
    headers: dict[str, str] = field(default_factory=dict)


def get_json(url: str, headers: dict[str, str] | None = None, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> HttpResponse:
    """Pede a resposta comprimida (gzip): JSON encolhe ~10× na rede (medido na OddsPapi: 4,2 MB → 0,4 MB)."""
    if not url.startswith("https://"):
        raise ValueError("Somente HTTPS.")
    request = urllib.request.Request(  # noqa: S310
        url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip", **(headers or {})}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (só https, checado acima)
            raw = _decode(response.read(), response.headers.get("Content-Encoding"))
            return HttpResponse(response.status, _parse(raw), _lower(dict(response.headers)))
    except urllib.error.HTTPError as error:
        raw = _decode(error.read(), error.headers.get("Content-Encoding") if error.headers else None)
        return HttpResponse(error.code, _parse(raw), _lower(dict(error.headers or {})))
    except (urllib.error.URLError, TimeoutError, OSError):
        raise HttpNetworkError from None


def post_json(
    url: str, body: dict[str, Any], headers: dict[str, str] | None = None, timeout: float = DEFAULT_TIMEOUT_SECONDS
) -> HttpResponse:
    """POST com corpo JSON (usado só pelo aviso no WhatsApp). Mesmas garantias do `get_json`: só HTTPS e nada da URL
    ou dos cabeçalhos nas exceções."""
    if not url.startswith("https://"):
        raise ValueError("Somente HTTPS.")
    request = urllib.request.Request(  # noqa: S310
        url,
        data=json.dumps(body).encode("utf-8"),
        method="POST",
        headers={"User-Agent": USER_AGENT, "Content-Type": "application/json", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (só https, checado acima)
            raw = _decode(response.read(), response.headers.get("Content-Encoding"))
            return HttpResponse(response.status, _parse(raw), _lower(dict(response.headers)))
    except urllib.error.HTTPError as error:
        raw = _decode(error.read(), error.headers.get("Content-Encoding") if error.headers else None)
        return HttpResponse(error.code, _parse(raw), _lower(dict(error.headers or {})))
    except (urllib.error.URLError, TimeoutError, OSError):
        raise HttpNetworkError from None


def _decode(raw: bytes, encoding: str | None) -> bytes:
    if encoding and encoding.lower() == "gzip":
        try:
            return gzip.decompress(raw)
        except (OSError, EOFError):
            return b""
    return raw


def get_bytes(url: str, timeout: float = 60) -> bytes:
    """Download de arquivo. Erros HTTP viram HttpStatusError, sem a URL na mensagem."""
    if not url.startswith("https://"):
        raise ValueError("Somente HTTPS.")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (só https, checado acima)
            data: bytes = response.read()
            return data
    except urllib.error.HTTPError as error:
        raise HttpStatusError(error.code) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise HttpNetworkError from None


class HttpStatusError(Exception):
    def __init__(self, status: int) -> None:
        super().__init__(f"HTTP {status}")
        self.status = status


def _parse(raw: bytes) -> Any:
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def _lower(headers: dict[str, str]) -> dict[str, str]:
    return {name.lower(): value for name, value in headers.items()}
