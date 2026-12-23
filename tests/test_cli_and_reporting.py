from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from typer.testing import CliRunner

from warehouse_sla_auditor.analytics import aggregate_carrier_bottlenecks
from warehouse_sla_auditor.cli import app
from warehouse_sla_auditor.engine import audit_shipments
from warehouse_sla_auditor.models import AuditConfig, ShipmentRecord
from warehouse_sla_auditor.reporter import render_json_report, render_markdown_report

runner = CliRunner()


def test_carrier_bottleneck_aggregation_and_p95() -> None:
    ref_now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    records = [
        ShipmentRecord(
            shipment_id="S1",
            warehouse_id="WH-1",
            carrier="FastTrack",
            arrived_at=datetime(2026, 12, 16, 0, 0, tzinfo=UTC),
            dispatched_at=datetime(2026, 12, 16, 6, 0, tzinfo=UTC),
            sla_target_hours=24.0,
        ),
        ShipmentRecord(
            shipment_id="S2",
            warehouse_id="WH-1",
            carrier="SlowFreight",
            arrived_at=datetime(2026, 12, 13, 12, 0, tzinfo=UTC),
            dispatched_at=None,
            sla_target_hours=24.0,
        ),
    ]
    summary = audit_shipments(records, config=AuditConfig(), reference_time=ref_now)
    metrics = aggregate_carrier_bottlenecks(summary)

    assert len(metrics) == 2
    assert metrics[0].carrier == "SlowFreight"
    assert metrics[0].breach_rate_pct == 100.0
    assert metrics[0].p95_dwell_hours == 72.0
    assert metrics[1].carrier == "FastTrack"
    assert metrics[1].breach_rate_pct == 0.0


def test_render_markdown_and_json_reports() -> None:
    ref_now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    records = [
        ShipmentRecord(
            shipment_id="S-99",
            warehouse_id="WH-BLR",
            carrier="Delhivery",
            arrived_at=datetime(2026, 12, 14, 0, 0, tzinfo=UTC),
            dispatched_at=None,
            sla_target_hours=24.0,
        )
    ]
    summary = audit_shipments(records, reference_time=ref_now)

    md = render_markdown_report(summary)
    assert "# Warehouse SLA Audit Report" in md
    assert "| Delhivery |" in md
    assert "| S-99 |" in md

    raw_json = render_json_report(summary)
    parsed = json.loads(raw_json)
    assert parsed["summary"]["breached_count"] == 1
    assert parsed["carrier_bottlenecks"][0]["carrier"] == "Delhivery"


def test_cli_audit_command_md_and_json(tmp_path: Path) -> None:
    csv_file = tmp_path / "sample.csv"
    csv_file.write_text(
        "shipment_id,warehouse_id,carrier,arrived_at,dispatched_at,sla_target_hours\n"
        "SHP-1,WH-01,BlueDart,2026-12-15T00:00:00Z,2026-12-15T10:00:00Z,24\n"
        "SHP-2,WH-01,Safexpress,2026-12-12T00:00:00Z,,24\n",
        encoding="utf-8",
    )
    out_md = tmp_path / "report.md"

    result = runner.invoke(
        app,
        [
            "audit",
            str(csv_file),
            "--format",
            "md",
            "--out",
            str(out_md),
            "--reference-time",
            "2026-12-16T00:00:00+00:00",
        ],
    )
    assert result.exit_code == 0, result.output
    assert out_md.exists()
    content = out_md.read_text(encoding="utf-8")
    assert "Safexpress" in content
    assert "SHP-2" in content


def test_cli_invalid_reference_time_exits_code_2(tmp_path: Path) -> None:
    """A malformed --reference-time exits cleanly with code 2 and a stderr message."""
    csv_file = tmp_path / "sample.csv"
    csv_file.write_text(
        "shipment_id,warehouse_id,carrier,arrived_at,dispatched_at,sla_target_hours\n"
        "SHP-1,WH-01,BlueDart,2026-12-15T00:00:00Z,2026-12-15T10:00:00Z,24\n",
        encoding="utf-8",
    )
    result = runner.invoke(
        app,
        [
            "audit",
            str(csv_file),
            "--format",
            "md",
            "--reference-time",
            "not-a-timestamp",
        ],
    )
    assert result.exit_code == 2
    assert "must be a valid ISO-8601 timestamp" in result.stderr
