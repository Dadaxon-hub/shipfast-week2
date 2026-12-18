"""T7: client for the ShipFast partner API (mock_api/server.py)."""
from __future__ import annotations

import datetime as dt
import time

import requests

RETRY_STATUSES = {429, 500, 502, 503, 504}


class ApiError(Exception):
    """Raised for API failures. `status` is the HTTP status code, or None for a timeout/connection error."""

    def __init__(self, status, message=""):
        super().__init__(f"API error {status}: {message}")
        self.status = status


def _day(day) -> dt.date:
    if isinstance(day, dt.datetime):
        return day.date()
    if isinstance(day, dt.date):
        return day
    return dt.date.fromisoformat(str(day).strip()[:10])


class ApiClient:
    def __init__(self, base_url, api_key, timeout=2.0, max_retries=4, backoff=0.5, sleep=time.sleep):
        self.base_url = str(base_url).rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff = backoff
        self.sleep = sleep
        self._rates: dict[dt.date, dict] = {}      # day asked for -> rates
        self._missing: set[dt.date] = set()        # days the API answered 404 for

    def get_json(self, path, params=None):
        url = self.base_url + path
        headers = {"X-API-Key": self.api_key}
        status = None
        for k in range(self.max_retries + 1):
            retry_after = None
            try:
                resp = requests.get(url, headers=headers, params=params, timeout=self.timeout)
            except (requests.Timeout, requests.ConnectionError):
                status = None
            else:
                status = resp.status_code
                if status == 200:
                    try:
                        return resp.json()
                    except ValueError as e:
                        raise ApiError(200, "invalid JSON") from e
                if status not in RETRY_STATUSES:
                    raise ApiError(status, f"GET {path}")
                try:
                    retry_after = float(resp.headers.get("Retry-After"))
                except (TypeError, ValueError):
                    retry_after = None
            if k < self.max_retries:
                wait = self.backoff * 2 ** k
                if retry_after is not None:
                    wait = max(retry_after, 0.0)
                self.sleep(wait)
        raise ApiError(status, f"GET {path} failed after {self.max_retries + 1} attempts")

    def get_rates(self, day) -> dict:
        day = _day(day)
        if day in self._rates:
            return self._rates[day]
        for back in range(8):                       # the day itself + at most 7 days back
            d = day - dt.timedelta(days=back)
            if d in self._rates:
                rates = self._rates[d]
            elif d in self._missing:
                continue
            else:
                try:
                    body = self.get_json("/rates", {"date": d.isoformat()})
                except ApiError as e:
                    if e.status == 404:
                        self._missing.add(d)
                        continue
                    raise
                rates = body["rates"]
                self._rates[d] = rates
            self._rates[day] = rates
            return rates
        raise ApiError(404, f"no rates between {day - dt.timedelta(days=7)} and {day}")

    def get_rate(self, day, currency: str) -> float:
        cur = str(currency).strip().upper()
        if cur == "USD":
            return 1.0
        rates = self.get_rates(day)
        if cur not in rates:
            raise KeyError(f"no rate for {cur} on {day}")
        return float(rates[cur])

    def get_all_customers(self) -> list:
        customers, page, seen = [], 1, set()
        while page is not None and page not in seen:
            seen.add(page)
            body = self.get_json("/customers", {"page": page})
            customers.extend(body["items"])
            page = body.get("next_page")
        return customers
