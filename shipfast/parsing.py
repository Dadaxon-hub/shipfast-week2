"""Parsers for messy real-world strings (DATASET.md section 5).

Every parser returns a value, returns None for an empty input, or raises
ValueError. None of them ever guesses.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

TASHKENT = timezone(timedelta(hours=5))
_CENT = Decimal("0.01")

# ---------------------------------------------------------------- money
_EMPTY_MONEY = {"", "-", "n/a", "na", "null", "none"}
_MONEY_TOKENS = re.compile(r"so'm|som|uzs|usd|kzt", re.IGNORECASE)


def _quantize(d: Decimal) -> Decimal:
    if not d.is_finite():
        raise ValueError(f"not a finite amount: {d!r}")
    q = d.quantize(_CENT)
    if q != d:
        raise ValueError(f"more than 2 decimals: {d!r}")
    return q


def _grouped_int(text: str, sep: str) -> str:
    """Validate thousands grouping of `text` split by `sep`; return the digits."""
    groups = text.split(sep)
    if not re.fullmatch(r"\d{1,3}", groups[0], re.ASCII):
        raise ValueError(f"bad thousands grouping: {text!r}")
    for g in groups[1:]:
        if not re.fullmatch(r"\d{3}", g, re.ASCII):
            raise ValueError(f"bad thousands grouping: {text!r}")
    return "".join(groups)


def parse_amount(value) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"not an amount: {value!r}")
    if isinstance(value, int):
        return _quantize(Decimal(value))
    if isinstance(value, Decimal):
        return _quantize(value)
    if not isinstance(value, str):
        raise ValueError(f"not an amount: {value!r}")

    s = value.strip()
    if s.lower() in _EMPTY_MONEY:
        return None
    s = re.sub(r"\s+", "", s)          # also removes U+00A0, U+202F, U+2009
    s = s.replace("$", "")
    s = _MONEY_TOKENS.sub("", s)

    negative = s.startswith("-")
    if negative:
        s = s[1:]
    if not s or not re.fullmatch(r"[\d.,]+", s, re.ASCII):
        raise ValueError(f"not an amount: {value!r}")

    has_dot, has_comma = "." in s, "," in s
    if has_dot and has_comma:
        dec = "." if s.rfind(".") > s.rfind(",") else ","
        thou = "," if dec == "." else "."
        int_part, _, frac = s.rpartition(dec)
        if dec in int_part:
            raise ValueError(f"not an amount: {value!r}")
        digits = _grouped_int(int_part, thou)
    elif has_dot or has_comma:
        sep = "." if has_dot else ","
        if s.count(sep) > 1:
            digits, frac = _grouped_int(s, sep), ""
        else:
            int_part, _, after = s.partition(sep)
            if len(after) in (1, 2):
                if not re.fullmatch(r"\d+", int_part, re.ASCII):
                    raise ValueError(f"not an amount: {value!r}")
                digits, frac = int_part, after
            elif len(after) == 3:
                digits, frac = _grouped_int(s, sep), ""
            else:
                raise ValueError(f"not an amount: {value!r}")
    else:
        digits, frac = s, ""

    if not re.fullmatch(r"\d+", digits, re.ASCII) or (frac and not re.fullmatch(r"\d{1,2}", frac, re.ASCII)):
        raise ValueError(f"not an amount: {value!r}")
    try:
        result = Decimal(f"{digits}.{frac}" if frac else digits)
    except InvalidOperation:
        raise ValueError(f"not an amount: {value!r}") from None
    if negative:
        result = -result
    return _quantize(result)


# ------------------------------------------------------------ datetimes
_DT_TIME = r"(\d{2}):(\d{2})(?::(\d{2}))?"
_RE_ISO = re.compile(rf"(\d{{4}})-(\d{{2}})-(\d{{2}})[ T]{_DT_TIME}(Z|[+-]\d{{2}}:\d{{2}})?", re.ASCII)
_RE_DMY = re.compile(rf"(\d{{2}})\.(\d{{2}})\.(\d{{4}}) {_DT_TIME}", re.ASCII)
_RE_MDY = re.compile(rf"(\d{{2}})/(\d{{2}})/(\d{{4}}) {_DT_TIME}", re.ASCII)
_RE_EPOCH = re.compile(r"\d{9,11}", re.ASCII)
_EPOCH0 = datetime(1970, 1, 1)


def _from_epoch(n: int) -> datetime:
    return _EPOCH0 + timedelta(seconds=n) + TASHKENT.utcoffset(None)


def parse_datetime(value) -> datetime | None:
    """Return a NAIVE datetime in Tashkent time (UTC+5)."""
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value
        return value.astimezone(TASHKENT).replace(tzinfo=None)
    if isinstance(value, bool):
        raise ValueError(f"not a datetime: {value!r}")
    if isinstance(value, int):
        value = str(value)
    if not isinstance(value, str):
        raise ValueError(f"not a datetime: {value!r}")

    s = value.strip()
    if not s:
        return None

    if _RE_EPOCH.fullmatch(s):
        return _from_epoch(int(s))

    try:
        m = _RE_ISO.fullmatch(s)
        if m:
            y, mo, d, h, mi, sec, tz = m.groups()
            dt = datetime(int(y), int(mo), int(d), int(h), int(mi), int(sec or 0))
            if tz is None:
                return dt
            if tz == "Z":
                offset = timedelta(0)
            else:
                sign = -1 if tz[0] == "-" else 1
                oh, om = int(tz[1:3]), int(tz[4:6])
                if om > 59:
                    raise ValueError("bad offset")
                offset = sign * timedelta(hours=oh, minutes=om)
                if abs(offset) >= timedelta(hours=24):
                    raise ValueError("bad offset")
            return dt - offset + timedelta(hours=5)
        m = _RE_DMY.fullmatch(s)
        if m:
            d, mo, y, h, mi, sec = m.groups()
            return datetime(int(y), int(mo), int(d), int(h), int(mi), int(sec or 0))
        m = _RE_MDY.fullmatch(s)
        if m:
            mo, d, y, h, mi, sec = m.groups()
            return datetime(int(y), int(mo), int(d), int(h), int(mi), int(sec or 0))
    except OverflowError as e:
        raise ValueError(f"not a datetime: {value!r}") from e
    raise ValueError(f"not a datetime: {value!r}")


# ---------------------------------------------------------------- dates
_RE_D_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})", re.ASCII)
_RE_D_DMY = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})", re.ASCII)
_RE_D_MDY = re.compile(r"(\d{2})/(\d{2})/(\d{4})", re.ASCII)


def parse_date(value) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise ValueError(f"not a date: {value!r}")
    s = value.strip()
    if not s:
        return None
    m = _RE_D_ISO.fullmatch(s)
    if m:
        y, mo, d = m.groups()
        return date(int(y), int(mo), int(d))
    m = _RE_D_DMY.fullmatch(s)
    if m:
        d, mo, y = m.groups()
        return date(int(y), int(mo), int(d))
    m = _RE_D_MDY.fullmatch(s)
    if m:
        mo, d, y = m.groups()
        return date(int(y), int(mo), int(d))
    raise ValueError(f"not a date: {value!r}")


# --------------------------------------------------------------- weight
_RE_WEIGHT = re.compile(r"(\d+(?:[.,]\d+)?)\s*(kg|g)?", re.IGNORECASE | re.ASCII)


def parse_weight(value) -> float | None:
    """Return kilograms, rounded to 3 decimals."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"not a weight: {value!r}")
    if isinstance(value, (int, float)):
        return round(float(value), 3)
    if not isinstance(value, str):
        raise ValueError(f"not a weight: {value!r}")
    s = value.strip()
    if not s:
        return None
    m = _RE_WEIGHT.fullmatch(s)
    if not m:
        raise ValueError(f"not a weight: {value!r}")
    number = float(m.group(1).replace(",", "."))
    if (m.group(2) or "kg").lower() == "g":
        number /= 1000
    return round(number, 3)


# ---------------------------------------------------------------- phone
def normalize_phone(value) -> str | None:
    """Uzbek phone to +998XXXXXXXXX, or None if it doesn't follow the rules."""
    if value is None:
        return None
    digits = re.sub(r"\D", "", str(value), flags=re.ASCII)
    if len(digits) == 12 and digits.startswith("998"):
        return "+" + digits
    if len(digits) == 9:
        return "+998" + digits
    if len(digits) == 10 and digits.startswith("8"):
        return "+998" + digits[-9:]
    return None
