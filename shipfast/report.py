"""T8: carrier report."""
from __future__ import annotations

import pandas as pd

REPORT_COLUMNS = ["carrier_code", "carrier_name", "shipments", "delivered", "on_time_rate",
                  "avg_transit_hours", "revenue_usd"]


def _isnull(v) -> bool:
    return v is None or (not isinstance(v, (str, bool)) and pd.isna(v))


def carrier_report(clean: pd.DataFrame, metrics: pd.DataFrame, carriers: list[dict], get_rate) -> pd.DataFrame:
    """T8. One row per carrier in carriers.json, sorted by carrier_code. get_rate(date, currency) -> float."""
    if isinstance(carriers, dict):
        carriers = carriers.get("carriers", [])
    if "shipment_id" not in metrics.columns:
        metrics = metrics.reset_index()
    m = {r["shipment_id"]: r for r in metrics.to_dict("records")}

    by_carrier: dict[str, list] = {}
    for r in clean.to_dict("records"):
        if r["status"] == "cancelled":
            continue
        by_carrier.setdefault(str(r["carrier_code"]).strip().upper(), []).append(r)

    rows = []
    for c in sorted(carriers, key=lambda c: c["code"]):
        items = by_carrier.get(str(c["code"]).strip().upper(), [])
        hours, flags, revenue, delivered = [], [], 0.0, 0
        for r in items:
            met = m.get(r["shipment_id"], {})
            if not _isnull(met.get("delivered_at")):
                delivered += 1
                if not _isnull(met.get("transit_hours")):
                    hours.append(float(met["transit_hours"]))
            if not _isnull(met.get("on_time")):
                flags.append(bool(met["on_time"]))
            day = pd.Timestamp(r["created_at"]).date()
            revenue += float(r["cost"]) / get_rate(day, r["currency"])
        rows.append({
            "carrier_code": c["code"],
            "carrier_name": c.get("name"),
            "shipments": len(items),
            "delivered": delivered,
            "on_time_rate": round(sum(flags) / len(flags), 4) if flags else None,
            "avg_transit_hours": round(sum(hours) / len(hours), 2) if hours else None,
            "revenue_usd": round(revenue, 2) if items else 0.0,
        })
    return pd.DataFrame(rows, columns=REPORT_COLUMNS, dtype=object).reset_index(drop=True)
