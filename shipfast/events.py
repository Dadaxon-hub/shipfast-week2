"""T5-T6: tracking events and delivery metrics."""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import pandas as pd

from .parsing import parse_datetime

EVENT_COLUMNS = ["event_id", "shipment_id", "type", "ts"]


def _empty(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def read_events(folder) -> tuple[pd.DataFrame, dict]:
    """T5. Read every *.jsonl file in folder -> (events DataFrame, stats dict)."""
    files = sorted(p for p in Path(folder).glob("*.jsonl") if p.is_file())
    lines = bad = dups = 0
    seen: set[str] = set()
    rows = []
    for path in files:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if not line.strip():
                    continue
                lines += 1
                try:
                    obj = json.loads(line)
                except ValueError:
                    bad += 1
                    continue
                if not isinstance(obj, dict) or any(_empty(obj.get(k)) for k in EVENT_COLUMNS):
                    bad += 1
                    continue
                try:
                    ts = parse_datetime(obj["ts"])
                except ValueError:
                    ts = None
                if ts is None:
                    bad += 1
                    continue
                eid = str(obj["event_id"]).strip()
                if eid in seen:
                    dups += 1
                    continue
                seen.add(eid)
                rows.append({
                    "event_id": eid,
                    "shipment_id": str(obj["shipment_id"]).strip(),
                    "type": str(obj["type"]).strip(),
                    "ts": ts,
                })
    events = pd.DataFrame(rows, columns=EVENT_COLUMNS)
    events = events.sort_values(["ts", "event_id"], kind="stable").reset_index(drop=True)
    stats = {"files": len(files), "lines": lines, "bad_lines": bad,
             "duplicates": dups, "events": len(events)}
    return events, stats


def _py(ts):
    return pd.Timestamp(ts).to_pydatetime()


def delivery_metrics(clean: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """T6. One row per clean shipment: shipment_id, delivered_at, transit_hours, on_time."""
    delivered: dict[str, list] = defaultdict(list)
    if len(events):
        d = events[events["type"] == "delivered"]
        for sid, ts in zip(d["shipment_id"], d["ts"]):
            delivered[sid].append(_py(ts))

    out = []
    for r in clean.sort_values("shipment_id", kind="stable").itertuples(index=False):
        created = _py(r.created_at)
        at = None
        if r.status != "cancelled":
            ok = [t for t in delivered.get(r.shipment_id, []) if t >= created]
            at = min(ok) if ok else None
        hours = round((at - created).total_seconds() / 3600, 2) if at else None
        promised = r.promised_date
        if promised is None or pd.isna(promised):
            on_time = None
        else:
            promised = promised.date() if hasattr(promised, "hour") else promised
            on_time = (at.date() <= promised) if at else None
        out.append({"shipment_id": r.shipment_id, "delivered_at": at,
                    "transit_hours": hours, "on_time": on_time})
    df = pd.DataFrame(out, columns=["shipment_id", "delivered_at", "transit_hours", "on_time"], dtype=object)
    return df.reset_index(drop=True)
