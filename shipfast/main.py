"""T10: the pipeline.

    python -m shipfast.main --data data --out out --api-url http://localhost:8000 --api-key dev-key [--dsn ...]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import pandas as pd

from .api import ApiClient
from .cleaning import CLEAN_COLUMNS, clean_shipments, load_reference, read_shipments
from .events import delivery_metrics, read_events
from .report import REPORT_COLUMNS, carrier_report

DT_FMT = "%Y-%m-%d %H:%M:%S"


def _none(v) -> bool:
    return v is None or (not isinstance(v, (str, bool)) and pd.isna(v))


def _dt(v):
    return "" if _none(v) else pd.Timestamp(v).strftime(DT_FMT)


def _date(v):
    return "" if _none(v) else pd.Timestamp(v).strftime("%Y-%m-%d")


def _num(places):
    return lambda v: "" if _none(v) else f"{float(v):.{places}f}"


def _cost(v):
    return "" if _none(v) else f"{v:.2f}"


def _bool(v):
    return "" if _none(v) else ("true" if v else "false")


def _text(v):
    return "" if _none(v) else str(v)


def _write(path: Path, df: pd.DataFrame, columns: list[str], fmt: dict) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(columns)
        for rec in df.to_dict("records"):
            w.writerow([fmt.get(c, _text)(rec[c]) for c in columns])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--api-url", required=True)
    ap.add_argument("--api-key", required=True)
    ap.add_argument("--dsn", help="optional: also load the clean shipments into PostgreSQL")
    a = ap.parse_args(argv)

    data, out = Path(a.data), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    carriers, cities = load_reference(data)
    raw = read_shipments(data / "shipments.csv")
    clean, rejects = clean_shipments(raw, carriers, cities)

    events, stats = read_events(data / "events")
    metrics = delivery_metrics(clean, events)

    client = ApiClient(a.api_url, a.api_key)
    report = carrier_report(clean, metrics, carriers, client.get_rate)
    customers = client.get_all_customers()

    if a.dsn:
        from .load import load_shipments
        load_shipments(clean, a.dsn)

    _write(out / "clean_shipments.csv", clean, CLEAN_COLUMNS, {
        "created_at": _dt, "updated_at": _dt, "promised_date": _date,
        "weight_kg": _num(3), "cost": _cost})
    _write(out / "rejects.csv", rejects, ["row", "shipment_id", "reason"], {})
    _write(out / "delivery_metrics.csv", metrics, ["shipment_id", "delivered_at", "transit_hours", "on_time"], {
        "delivered_at": _dt, "transit_hours": _num(2), "on_time": _bool})
    _write(out / "carrier_report.csv", report, REPORT_COLUMNS, {
        "shipments": _text, "delivered": _text, "on_time_rate": _num(4),
        "avg_transit_hours": _num(2), "revenue_usd": _num(2)})

    summary = {
        "rows_read": len(raw),
        "clean": len(clean),
        "rejected": len(rejects),
        "rejects_by_reason": {k: int(v) for k, v in sorted(rejects["reason"].value_counts().items())},
        "events": stats,
        "customers": len(customers),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
