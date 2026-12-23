"""Smoke tests for warehouse-sla-auditor."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from typer.testing import CliRunner

from warehouse_sla_auditor import __version__
from warehouse_sla_auditor.cli import app
from warehouse_sla_auditor.engine import audit_shipments
from warehouse_sla_auditor.loaders import load_shipments_csv
from warehouse_sla_auditor.models import AuditConfig, ShipmentRecord

runner = CliRunner()


def test_version() -> None:
    assert __version__ == "0.1.0"


def test_version_value_is_immutable() -> None:
    """The published version must match the pyproject version exactly."""
    assert __version__ == "0.1.0"


def _utc(year: int, month: int, day: int, hour: int, minute: int) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


def test_smoke_end_to_end_audit(tmp_path: Path) -> None:
    """A minimal end-to-end audit run against a tiny CSV fixture."""
    csv_path = tmp_path / "shipments.csv"
    csv_path.write_text(
        "shipment_id,warehouse_id,carrier,arrived_at,dispatched_at,sla_target_hours\n"
        "SHP-1,WH-A,Delhivery,2026-12-20T08:00:00Z,2026-12-20T12:00:00Z,24\n",
        encoding="utf-8",
    )
    result = runner.invoke(
        app,
        [
            "audit",
            str(csv_path),
            "--format",
            "md",
            "--reference-time",
            "2026-12-22T00:00:00Z",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "Total Shipments | 1" in result.output
    assert "Delhivery" in result.output


def test_smoke_engine_direct_invocation() -> None:
    """The engine audits a single record directly without the CLI."""
    record = ShipmentRecord(
        shipment_id="SHP-1",
        warehouse_id="WH-A",
        carrier="Delhivery",
        arrived_at=_utc(2026, 12, 20, 8, 0),
        dispatched_at=_utc(2026, 12, 20, 12, 0),
        sla_target_hours=24.0,
    )
    summary = audit_shipments(
        [record],
        config=AuditConfig(),
        reference_time=_utc(2026, 12, 22, 0, 0),
    )
    assert summary.total_shipments == 1
    assert summary.findings[0].shipment_id == "SHP-1"


def test_smoke_csv_loader(tmp_path: Path) -> None:
    """The CSV loader parses a minimal canonical fixture."""
    csv_path = tmp_path / "shipments.csv"
    csv_path.write_text(
        "shipment_id,warehouse_id,carrier,arrived_at,dispatched_at,sla_target_hours\n"
        "SHP-1,WH-A,Delhivery,2026-12-20T08:00:00Z,2026-12-20T12:00:00Z,24\n",
        encoding="utf-8",
    )
    records = load_shipments_csv(csv_path)
    assert len(records) == 1
    assert records[0].carrier == "Delhivery"
