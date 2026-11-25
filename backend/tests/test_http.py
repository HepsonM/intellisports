import gzip
import io
import json
import urllib.error
import urllib.request

import pytest

from intellisports.services import http


class _FakeResponse(io.BytesIO):
    def __init__(self, body: bytes, headers: dict[str, str], status: int = 200) -> None:
        super().__init__(body)
        self.headers = headers
        self.status = status


def test_requests_and_decodes_gzip(monkeypatch):
    seen = {}
    payload = {"ok": True, "itens": list(range(100))}

    def fake_urlopen(request, timeout):
        seen["encoding"] = request.get_header("Accept-encoding")
        return _FakeResponse(gzip.compress(json.dumps(payload).encode()), {"Content-Encoding": "gzip"})

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    response = http.get_json("https://exemplo.com/x")
    assert seen["encoding"] == "gzip" and response.body == payload


def test_plain_response_still_works(monkeypatch):
    monkeypatch.setattr(urllib.request, "urlopen", lambda request, timeout: _FakeResponse(b'{"a": 1}', {}))
    assert http.get_json("https://exemplo.com/x").body == {"a": 1}


def test_gzip_error_body_is_decoded(monkeypatch):
    def fake_urlopen(request, timeout):
        body = io.BytesIO(gzip.compress(b'{"error": {"code": "RATE_LIMITED"}}'))
        raise urllib.error.HTTPError("https://exemplo.com/x", 429, "x", {"Content-Encoding": "gzip"}, body)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    response = http.get_json("https://exemplo.com/x")
    assert response.status == 429 and response.body == {"error": {"code": "RATE_LIMITED"}}


def test_only_https():
    with pytest.raises(ValueError):
        http.get_json("http://exemplo.com/x")
