import datetime as dt
from decimal import Decimal

import pandas as pd

from shipfast.events import delivery_metrics, read_events
from shipfast.report import carrier_report


def test_read_events_and_metrics(tmp_path):
    (tmp_path / "a.jsonl").write_text(
        '{"event_id":"E1","shipment_id":"S1","type":"delivered","ts":"2026-11-05T10:00:00+05:00"}\n'
        '\n{"event_id":"E2","shipment_id":"S1","type":"delivered","ts":"2026-11-01T10:00:00Z"}\n'   # before creation
        '{"event_id":"E1","shipment_id":"S1","type":"delivered","ts":"2026-11-05T10:00:00+05:00"}\n'  # duplicate
        '{"event_id":"E3","shipment_id":"S2","type":"delivered","ts":"2026-11-05T10:00:00Z"}\n'
        '{"event_id":"E4","shipment_id":"S1"\n[1]\n'
        '{"event_id":"","shipment_id":"S1","type":"x","ts":"2026-11-05T10:00:00Z"}\n'
        '{"event_id":"E5","shipment_id":"S1","type":"x","ts":"nope"}\n')
    (tmp_path / "ignore.txt").write_text("x")
    ev, st = read_events(tmp_path)
    assert st == {"files": 1, "lines": 8, "bad_lines": 4, "duplicates": 1, "events": 3}
    clean = pd.DataFrame({
        "shipment_id": ["S1", "S2", "S3"], "carrier_code": ["SWF"] * 3,
        "created_at": pd.to_datetime(["2026-11-03 10:00"] * 3),
        "promised_date": [dt.date(2026, 11, 5), None, dt.date(2026, 11, 5)],
        "cost": [Decimal("12000"), Decimal("24000"), Decimal("5")], "currency": ["UZS", "UZS", "UZS"],
        "status": ["in_transit", "delivered", "cancelled"]})
    m = delivery_metrics(clean, ev)
    assert m.delivered_at[0] == dt.datetime(2026, 11, 5, 10, 0) and m.transit_hours[0] == 48.0
    assert m.on_time[0] is True and m.on_time[1] is None and m.delivered_at[2] is None
    r = carrier_report(clean, m, [{"code": "SWF", "name": "Swift"}, {"code": "ZZZ", "name": "Z"}], lambda d, c: 12000.0)
    assert r.shipments[0] == 2 and r.delivered[0] == 2 and r.on_time_rate[0] == 1.0
    assert r.revenue_usd[0] == 3.0 and r.shipments[1] == 0 and r.revenue_usd[1] == 0.0
