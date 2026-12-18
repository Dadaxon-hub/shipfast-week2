"""Reading and cleaning the shipment export (T4)."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd

from .parsing import normalize_phone, parse_amount, parse_date, parse_datetime, parse_weight

CLEAN_COLUMNS = [
    "shipment_id", "customer_phone", "carrier_code", "origin_city", "dest_city",
    "created_at", "promised_date", "weight_kg", "cost", "currency", "status", "updated_at",
]
VALID_STATUSES = {"created", "in_transit", "delivered", "cancelled", "lost"}


def load_reference(data_dir) -> tuple[list[dict], dict]:
    """Given: returns (carriers, cities) from carriers.json and cities.json."""
    d = Path(data_dir)
    carriers = json.loads((d / "carriers.json").read_text(encoding="utf-8"))["carriers"]
    cities = json.loads((d / "cities.json").read_text(encoding="utf-8"))
    return carriers, cities


def read_shipments(path) -> pd.DataFrame:
    """Given: every column as a string, empty cells as "" (not NaN)."""
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def carrier_list(carriers) -> list[dict]:
    """Normalise the carriers input to a list of dicts with `code` and `name`.

    Accepts the whole carriers.json object, its "carriers" list, a list of codes,
    or a {code: name} mapping.
    """
    if isinstance(carriers, dict):
        if "carriers" in carriers:
            carriers = carriers["carriers"]
        else:
            return [
                {"code": str(k), "name": (v.get("name") if isinstance(v, dict) else v)}
                for k, v in carriers.items()
            ]
    out = []
    for c in carriers:
        if isinstance(c, dict):
            out.append(c)
        else:
            out.append({"code": str(c), "name": None})
    return out


def city_lookup(cities) -> dict[str, str]:
    if isinstance(cities, dict) and isinstance(cities.get("cities"), dict):
        cities = cities["cities"]
    lookup: dict[str, str] = {}
    for canonical in cities:
        lookup.setdefault(canonical.strip().casefold(), canonical)
    for canonical, aliases in cities.items():
        for alias in aliases or []:
            lookup.setdefault(str(alias).strip().casefold(), canonical)
    return lookup


def normalize_status(value) -> str:
    s = _s(value).lower().replace("-", "_").replace(" ", "_")
    return "cancelled" if s == "canceled" else s


def _s(value) -> str:
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return ""
    return str(value).strip()


def _parse_or_none(fn, value):
    try:
        return fn(value)
    except ValueError:
        return None


def clean_shipments(raw: pd.DataFrame, carriers, cities) -> tuple[pd.DataFrame, pd.DataFrame]:
    codes = {_s(c.get("code")).upper() for c in carrier_list(carriers)}
    city_map = city_lookup(cities)
    rows = raw.reset_index(drop=True).to_dict("records")

    rejects: list[tuple[int, str, str]] = []
    latest: dict[str, tuple[datetime, int, dict]] = {}

    for n, rec in enumerate(rows, start=1):
        sid = _s(rec.get("shipment_id"))
        if not sid:
            rejects.append((n, "", "MISSING_ID"))
            continue
        upd = _parse_or_none(parse_datetime, _s(rec.get("updated_at"))) or datetime.min
        best = latest.get(sid)
        # greatest updated_at wins; on a tie the later row wins
        if best is None or upd >= best[0]:
            latest[sid] = (upd, n, rec)

    clean_rows = []
    for sid, (upd, n, rec) in latest.items():
        reason = None

        created = _parse_or_none(parse_datetime, _s(rec.get("created_at")))
        promised, promised_ok = None, True
        try:
            promised = parse_date(_s(rec.get("promised_date")))
        except ValueError:
            promised_ok = False
        weight = _parse_or_none(parse_weight, _s(rec.get("weight_kg")))
        cost = _parse_or_none(parse_amount, _s(rec.get("cost")))
        carrier = _s(rec.get("carrier_code")).upper()
        origin = city_map.get(_s(rec.get("origin_city")).casefold())
        dest = city_map.get(_s(rec.get("dest_city")).casefold())
        status = normalize_status(rec.get("status"))

        if created is None or not promised_ok:
            reason = "BAD_DATE"
        elif weight is None or weight <= 0:
            reason = "BAD_WEIGHT"
        elif cost is None or cost <= 0:
            reason = "BAD_COST"
        elif carrier not in codes:
            reason = "UNKNOWN_CARRIER"
        elif origin is None or dest is None:
            reason = "UNKNOWN_CITY"
        elif status not in VALID_STATUSES:
            reason = "BAD_STATUS"

        if reason:
            rejects.append((n, sid, reason))
            continue
        clean_rows.append({
            "shipment_id": sid,
            "customer_phone": normalize_phone(_s(rec.get("customer_phone"))),
            "carrier_code": carrier,
            "origin_city": origin,
            "dest_city": dest,
            "created_at": created,
            "promised_date": promised,
            "weight_kg": weight,
            "cost": cost,
            "currency": _s(rec.get("currency")).upper(),
            "status": status,
            "updated_at": upd,
        })

    # object dtype keeps None as None (pandas 3 would turn it into NaN in string columns)
    clean = pd.DataFrame(clean_rows, columns=CLEAN_COLUMNS, dtype=object)
    clean["created_at"] = pd.to_datetime(clean["created_at"])
    clean["updated_at"] = pd.to_datetime(clean["updated_at"])
    clean["weight_kg"] = clean["weight_kg"].astype(float)
    clean = clean.sort_values("shipment_id", kind="stable").reset_index(drop=True)

    rejects_df = pd.DataFrame(rejects, columns=["row", "shipment_id", "reason"])
    rejects_df = rejects_df.sort_values("row", kind="stable").reset_index(drop=True)
    rejects_df["row"] = rejects_df["row"].astype(int)
    return clean, rejects_df
