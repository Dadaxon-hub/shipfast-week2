import datetime as dt
from decimal import Decimal

import pytest

from shipfast.parsing import normalize_phone, parse_amount, parse_date, parse_datetime, parse_weight


@pytest.mark.parametrize("s,exp", [
    ("125 000", "125000.00"), ("1,250.50", "1250.50"), ("1.250,50", "1250.50"), ("$12.50", "12.50"),
    ("98 000 so'm", "98000.00"), ("12,5", "12.50"), ("125,000", "125000.00"), ("1.250.000", "1250000.00"),
    ("-5", "-5.00"), ("1 250", "1250.00"),
])
def test_amount_ok(s, exp):
    assert parse_amount(s) == Decimal(exp)


@pytest.mark.parametrize("s", ["", " ", "-", "n/a", "NA", "null", "None"])
def test_amount_empty(s):
    assert parse_amount(s) is None


@pytest.mark.parametrize("s", ["12,5055", "1.234,567", "1,2345", "abc", "1.25.5", "1250,000", "$"])
def test_amount_bad(s):
    with pytest.raises(ValueError):
        parse_amount(s)


def test_amount_types():
    assert parse_amount(5) == Decimal("5.00")
    assert parse_amount(Decimal("1.5")) == Decimal("1.50")


def test_datetime_formats():
    assert parse_datetime("2026-11-03 14:22") == dt.datetime(2026, 11, 3, 14, 22)
    assert parse_datetime(" 2026-11-03T14:22:05 ") == dt.datetime(2026, 11, 3, 14, 22, 5)
    assert parse_datetime("11/03/2026 14:22:05") == dt.datetime(2026, 11, 3, 14, 22, 5)
    assert parse_datetime("2026-11-03T12:00:00+03:00") == dt.datetime(2026, 11, 3, 14, 0)
    assert parse_datetime("1795879181") == dt.datetime.fromtimestamp(1795879181, dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(hours=5)
    assert parse_datetime("") is None and parse_datetime(None) is None


@pytest.mark.parametrize("s", ["31.11.2026 10:00", "2026-11-03", "yesterday", "2026-11-03 25:00"])
def test_datetime_bad(s):
    with pytest.raises(ValueError):
        parse_datetime(s)


def test_date_and_weight_and_phone():
    assert parse_date("2026-11-30") == dt.date(2026, 11, 30)
    assert parse_date("") is None
    with pytest.raises(ValueError):
        parse_date("30-11-2026")
    assert parse_weight("1,5") == 1.5 and parse_weight("0.7KG") == 0.7 and parse_weight("2.25 kg") == 2.25
    assert parse_weight("") is None
    with pytest.raises(ValueError):
        parse_weight("5 lb")
    assert normalize_phone("8 90 123-45-67") == "+998901234567"
    assert normalize_phone("+998 90 123 45 67") == "+998901234567"
    assert normalize_phone("n/a") is None
