from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from warehouse_sla_auditor.cli import app
from warehouse_sla_auditor.loaders import load_shipments_csv_with_preset

runner = CliRunner()


def test_dataco_preset_and_quarantine_clock_skew(tmp_path: Path) -> None:
    csv_file = tmp_path / "dataco_sample.csv"
    csv_file.write_text(
        "Order Id,Order Region,Shipping Mode,order date (DateOrders),shipping date (DateOrders),Days for shipment (scheduled)\n"
        "DC-101,Southeast Asia,Standard Class,1/31/2018 10:00,2/2/2018 14:00,4\n"
        "DC-BAD,Southeast Asia,First Class,2/5/2018 10:00,2/4/2018 08:00,1\n",
        encoding="utf-8",
    )

    records, quarantined = load_shipments_csv_with_preset(
        csv_file, preset="dataco", quarantine_invalid=True
    )
    assert len(records) == 1
    assert records[0].shipment_id == "DC-101"
    assert records[0].carrier == "Standard Class"
    assert records[0].sla_target_hours == 96.0
    assert len(quarantined) == 1
    assert quarantined[0]["shipment_id"] == "DC-BAD"


def test_olist_preset_cli_with_quarantine_output(tmp_path: Path) -> None:
    csv_file = tmp_path / "olist_sample.csv"
    csv_file.write_text(
        "order_id,order_approved_at,order_delivered_carrier_date,order_delivered_customer_date,order_estimated_delivery_date\n"
        "ORD-1,2018-05-01 10:00:00,2018-05-02 18:00:00,2018-05-05 12:00:00,2018-05-10 00:00:00\n"
        "ORD-SKEW,2018-05-05 10:00:00,2018-05-04 08:00:00,,2018-05-10 00:00:00\n",
        encoding="utf-8",
    )
    out_md = tmp_path / "olist_report.md"
    quarantine_csv = tmp_path / "quarantine.csv"

    result = runner.invoke(
        app,
        [
            "audit",
            str(csv_file),
            "--preset",
            "olist",
            "--out",
            str(out_md),
            "--quarantine-out",
            str(quarantine_csv),
        ],
    )
    assert result.exit_code == 0, result.output
    assert out_md.exists()
    assert quarantine_csv.exists()
    assert "ORD-SKEW" in quarantine_csv.read_text(encoding="utf-8")


def test_unparseable_timestamp_quarantined(tmp_path: Path) -> None:
    """An unparseable timestamp is quarantined rather than leaking raw text."""
    csv_file = tmp_path / "bad_ts.csv"
    csv_file.write_text(
        "shipment_id,warehouse_id,carrier,arrived_at,dispatched_at,sla_target_hours\n"
        "SHP-1,WH-A,Delhivery,not-a-timestamp,2026-12-20T12:00:00Z,24\n"
        "SHP-2,WH-B,Safexpress,2026-12-20T08:00:00Z,,24\n",
        encoding="utf-8",
    )
    records, quarantined = load_shipments_csv_with_preset(
        csv_file, preset="canonical", quarantine_invalid=True
    )
    # Only the valid row is loaded; the bad-timestamp row is quarantined.
    assert len(records) == 1
    assert records[0].shipment_id == "SHP-2"
    assert len(quarantined) == 1
    assert quarantined[0]["shipment_id"] == "SHP-1"
