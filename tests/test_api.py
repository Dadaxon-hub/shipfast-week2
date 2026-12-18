import datetime as dt

import pytest
import requests

from shipfast import api
from shipfast.api import ApiClient, ApiError


class R:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self._b, self.headers = status, body, headers or {}

    def json(self):
        return self._b


def client(monkeypatch, script, **kw):
    calls, sleeps = [], []

    def fake_get(url, headers=None, params=None, timeout=None):
        calls.append((url, params))
        r = script.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(api.requests, "get", fake_get)
    return ApiClient("http://x", "k", sleep=sleeps.append, **kw), calls, sleeps


def test_retry_then_ok(monkeypatch):
    c, calls, sleeps = client(monkeypatch, [R(503), R(429, headers={"Retry-After": "3"}), requests.Timeout(), R(200, {"a": 1})])
    assert c.get_json("/p") == {"a": 1}
    assert sleeps == [0.5, 3.0, 2.0] and len(calls) == 4


def test_gives_up(monkeypatch):
    c, calls, _ = client(monkeypatch, [R(500)] * 5)
    with pytest.raises(ApiError) as e:
        c.get_json("/p")
    assert e.value.status == 500 and len(calls) == 5


def test_timeout_status_none(monkeypatch):
    c, _, _ = client(monkeypatch, [requests.ConnectionError()] * 5)
    with pytest.raises(ApiError) as e:
        c.get_json("/p")
    assert e.value.status is None


def test_no_retry_on_401(monkeypatch):
    c, calls, sleeps = client(monkeypatch, [R(401)])
    with pytest.raises(ApiError) as e:
        c.get_json("/p")
    assert e.value.status == 401 and len(calls) == 1 and not sleeps


def test_rates_fallback_and_cache(monkeypatch):
    c, calls, _ = client(monkeypatch, [R(404), R(404), R(200, {"rates": {"UZS": 12000.0}})])
    d = dt.date(2026, 11, 29)
    assert c.get_rates(d) == {"UZS": 12000.0}
    assert c.get_rate(d, "UZS") == 12000.0 and c.get_rate(d, "usd") == 1.0
    assert len(calls) == 3


def test_rates_none_found(monkeypatch):
    c, calls, _ = client(monkeypatch, [R(404)] * 8)
    with pytest.raises(ApiError):
        c.get_rates(dt.date(2026, 11, 29))
    assert len(calls) == 8


def test_customers_pages(monkeypatch):
    c, _, _ = client(monkeypatch, [R(200, {"items": [1, 2], "next_page": 2}), R(200, {"items": [3], "next_page": None})])
    assert c.get_all_customers() == [1, 2, 3]
