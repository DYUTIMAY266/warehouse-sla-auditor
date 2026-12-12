from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from warehouse_sla_auditor.engine import audit_shipments
from warehouse_sla_auditor.loaders import (
    LoadError,
    load_shipments_csv,
    load_shipments_json,
)
from warehouse_sla_auditor.models import AuditConfig, ShipmentRecord


def test_audit_healthy_and_breached_shipments() -> None:
    ref_now = datetime(2026, 12, 12, 18, 0, tzinfo=UTC)
    records = [
        ShipmentRecord(
            shipment_id="SHP-001",
            warehouse_id="WH-BBSR-01",
            carrier="Delhivery",
            arrived_at=datetime(2026, 12, 12, 6, 0, tzinfo=UTC),
            dispatched_at=datetime(2026, 12, 12, 14, 0, tzinfo=UTC),
            sla_target_hours=24.0,
        ),
        ShipmentRecord(
            shipment_id="SHP-002",
            warehouse_id="WH-BBSR-01",
            carrier="Safexpress",
            arrived_at=datetime(2026, 12, 9, 10, 0, tzinfo=UTC),
            dispatched_at=None,
            sla_target_hours=24.0,
        ),
    ]

    summary = audit_shipments(records, config=AuditConfig(), reference_time=ref_now)
    assert summary.total_shipments == 2
    assert summary.breached_count == 1
    assert summary.critical_count == 1
    assert summary.max_dwell_hours == 80.0

    by_id = {f.shipment_id: f for f in summary.findings}
    assert by_id["SHP-001"].severity == "ok"
    assert by_id["SHP-001"].sla_breached is False
    assert by_id["SHP-001"].dwell_hours == 8.0
    assert by_id["SHP-002"].severity == "critical"
    assert by_id["SHP-002"].sla_breached is True


def test_load_csv_and_json(tmp_path: Path) -> None:
    csv_path = tmp_path / "shipments.csv"
    csv_path.write_text(
        "shipment_id,warehouse_id,carrier,arrived_at,dispatched_at,sla_target_hours\n"
        "SHP-10,WH-01,BlueDart,2026-12-10T00:00:00Z,2026-12-10T12:00:00Z,24\n",
        encoding="utf-8",
    )
    loaded_csv = load_shipments_csv(csv_path)
    assert len(loaded_csv) == 1
    assert loaded_csv[0].shipment_id == "SHP-10"

    json_path = tmp_path / "shipments.json"
    json_path.write_text(
        '[{"shipment_id": "SHP-20", "warehouse_id": "WH-01", "carrier": "DTDC", "arrived_at": "2026-12-10T00:00:00Z", "sla_target_hours": 12}]',
        encoding="utf-8",
    )
    loaded_json = load_shipments_json(json_path)
    assert len(loaded_json) == 1
    assert loaded_json[0].carrier == "DTDC"


def test_invalid_chronology_and_bad_csv_raise() -> None:
    with pytest.raises(ValueError):
        ShipmentRecord(
            shipment_id="SHP-ERR",
            warehouse_id="WH-01",
            carrier="CarrierX",
            arrived_at=datetime(2026, 12, 12, 10, 0, tzinfo=UTC),
            dispatched_at=datetime(2026, 12, 12, 8, 0, tzinfo=UTC),
        )

    with pytest.raises(LoadError):
        load_shipments_csv(Path("nonexistent_file_xyz.csv"))
