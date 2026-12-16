from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from warehouse_sla_auditor.cli import app
from warehouse_sla_auditor.engine import audit_shipments
from warehouse_sla_auditor.loaders import (
    LoadError,
    load_shipments_csv_with_preset,
    load_shipments_csv_with_preset_stats,
)
from warehouse_sla_auditor.models import AuditConfig, ShipmentRecord

runner = CliRunner()

DATACO_HEADER = (
    "Order Id,Order Region,Shipping Mode,order date (DateOrders),"
    "shipping date (DateOrders),Days for shipment (scheduled),Order Item Id\n"
)


def test_dedupe_by_shipment_collapses_dataco_line_items(tmp_path: Path) -> None:
    csv_file = tmp_path / "dataco_duplicates.csv"
    csv_file.write_text(
        DATACO_HEADER
        + "ORD-DUP-1,Southeast Asia,Standard Class,1/31/2018 00:00,2/2/2018 04:00,4,1\n"
        + "ORD-DUP-1,Southeast Asia,Standard Class,1/31/2018 00:00,2/2/2018 04:00,4,2\n"
        + "ORD-DUP-1,Southeast Asia,Standard Class,1/31/2018 00:00,2/2/2018 04:00,4,3\n"
        + "ORD-DUP-2,Western Europe,Second Class,1/31/2018 00:00,2/2/2018 12:00,2,1\n"
        + "ORD-DUP-2,Western Europe,Second Class,1/31/2018 00:00,2/2/2018 12:00,2,2\n",
        encoding="utf-8",
    )
    records, _, collapsed = load_shipments_csv_with_preset_stats(
        csv_file, preset="dataco", dedupe_by_shipment=True
    )
    assert [record.shipment_id for record in records] == ["ORD-DUP-1", "ORD-DUP-2"]
    assert collapsed == 3

    out_json = tmp_path / "deduped.json"
    result = runner.invoke(
        app,
        [
            "audit",
            str(csv_file),
            "--preset",
            "dataco",
            "--dedupe-by-shipment",
            "--format",
            "json",
            "--out",
            str(out_json),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "duplicates collapsed: 3" in result.output
    payload = json.loads(out_json.read_text(encoding="utf-8"))
    assert payload["summary"]["total_shipments"] == 2
    assert payload["summary"]["breached_count"] == 1
    assert [item["shipment_id"] for item in payload["summary"]["findings"]] == [
        "ORD-DUP-1",
        "ORD-DUP-2",
    ]


def test_sla_aware_alerts_keep_on_time_long_sla_shipment_ok() -> None:
    record = ShipmentRecord(
        shipment_id="ORD-STD-1",
        warehouse_id="Western Europe",
        carrier="Standard Class",
        arrived_at=datetime(2018, 1, 31, 0, 0, tzinfo=UTC),
        dispatched_at=datetime(2018, 2, 3, 0, 0, tzinfo=UTC),
        sla_target_hours=96.0,
    )
    assert AuditConfig().sla_aware_alerts is True

    aware = audit_shipments([record], config=AuditConfig(sla_aware_alerts=True))
    assert aware.findings[0].dwell_hours == 72.0
    assert aware.findings[0].sla_breached is False
    assert aware.findings[0].severity == "ok"
    assert aware.critical_count == 0
    assert aware.warning_count == 0

    strict = audit_shipments([record], config=AuditConfig(sla_aware_alerts=False))
    assert strict.findings[0].sla_breached is False
    assert strict.findings[0].severity == "critical"
    assert strict.critical_count == 1


def test_dataco_same_day_sla_uses_configurable_target(tmp_path: Path) -> None:
    csv_file = tmp_path / "dataco_same_day.csv"
    csv_file.write_text(
        DATACO_HEADER
        + "ORD-SAME-DAY,Central America,Same Day,1/31/2018 00:00,1/31/2018 12:00,0,1\n",
        encoding="utf-8",
    )

    tight_records, _ = load_shipments_csv_with_preset(
        csv_file, preset="dataco", same_day_sla_hours=8.0
    )
    assert tight_records[0].sla_target_hours == 8.0
    tight_summary = audit_shipments(tight_records)
    assert tight_summary.findings[0].dwell_hours == 12.0
    assert tight_summary.findings[0].sla_breached is True
    assert tight_summary.breached_count == 1

    relaxed_records, _ = load_shipments_csv_with_preset(
        csv_file, preset="dataco", same_day_sla_hours=12.0
    )
    assert relaxed_records[0].sla_target_hours == 12.0
    relaxed_summary = audit_shipments(relaxed_records)
    assert relaxed_summary.findings[0].sla_breached is False
    assert relaxed_summary.findings[0].severity == "ok"

    with pytest.raises(LoadError):
        load_shipments_csv_with_preset(
            csv_file, preset="dataco", same_day_sla_hours=0.0
        )
