"""Typer CLI entrypoint for warehouse-sla-auditor."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

import typer

from warehouse_sla_auditor.engine import audit_shipments
from warehouse_sla_auditor.loaders import (
    LoadError,
    PresetName,
    dedupe_shipment_records,
    load_shipments_csv_with_preset_stats,
    load_shipments_json,
    write_quarantine_csv,
)
from warehouse_sla_auditor.models import AuditConfig
from warehouse_sla_auditor.reporter import render_json_report, render_markdown_report

app = typer.Typer(
    name="warehouse-sla-auditor",
    help="Deterministic CLI for auditing warehouse dwell times, carrier bottlenecks, and shipment SLA breaches.",
    no_args_is_help=True,
)


@app.callback()
def main() -> None:
    """Warehouse SLA Auditor CLI."""


@app.command("audit")
def audit_command(
    input_path: Annotated[
        Path,
        typer.Argument(help="Path to shipment CSV or JSON file."),
    ],
    preset: Annotated[
        PresetName,
        typer.Option(
            "--preset", "-p", help="CSV schema preset: canonical, dataco, or olist."
        ),
    ] = "canonical",
    report_format: Annotated[
        Literal["md", "json"],
        typer.Option("--format", "-f", help="Output report format: md or json."),
    ] = "md",
    output_path: Annotated[
        Path | None,
        typer.Option("--out", "-o", help="Optional output file path."),
    ] = None,
    quarantine_out: Annotated[
        Path | None,
        typer.Option(
            "--quarantine-out",
            help="Write invalid/clock-skew CSV rows here instead of aborting.",
        ),
    ] = None,
    dedupe_by_shipment: Annotated[
        bool,
        typer.Option(
            "--dedupe-by-shipment",
            help="Collapse duplicate shipment_id rows, keeping the first seen record.",
        ),
    ] = False,
    sla_aware_alerts: Annotated[
        bool,
        typer.Option(
            "--sla-aware-alerts/--no-sla-aware-alerts",
            help="Only escalate dwell alerts beyond each shipment's own SLA target.",
        ),
    ] = True,
    same_day_sla_hours: Annotated[
        float,
        typer.Option(
            "--same-day-sla-hours",
            help="SLA target in hours for DataCo zero-day (Same Day) shipments.",
        ),
    ] = 12.0,
    dwell_warning_hours: Annotated[
        float,
        typer.Option("--dwell-warning", help="Warning dwell threshold in hours."),
    ] = 24.0,
    dwell_critical_hours: Annotated[
        float,
        typer.Option("--dwell-critical", help="Critical dwell threshold in hours."),
    ] = 48.0,
    sla_grace_minutes: Annotated[
        float,
        typer.Option("--grace-minutes", help="SLA grace window in minutes."),
    ] = 0.0,
    reference_time: Annotated[
        str | None,
        typer.Option(
            "--reference-time", help="ISO-8601 UTC timestamp for open shipments."
        ),
    ] = None,
) -> None:
    """Audit a CSV or JSON shipment log and emit a Markdown or JSON incident report."""
    suffix = input_path.suffix.lower()
    quarantined: list[dict[str, object]] = []
    duplicates_collapsed = 0
    if same_day_sla_hours <= 0:
        typer.echo("Error: --same-day-sla-hours must be greater than 0.", err=True)
        raise typer.Exit(code=2)
    try:
        if suffix == ".csv":
            records, quarantined, duplicates_collapsed = (
                load_shipments_csv_with_preset_stats(
                    path=input_path,
                    preset=preset,
                    quarantine_invalid=quarantine_out is not None,
                    dedupe_by_shipment=dedupe_by_shipment,
                    same_day_sla_hours=same_day_sla_hours,
                )
            )
        elif suffix == ".json":
            records = load_shipments_json(input_path)
            if dedupe_by_shipment:
                records, duplicates_collapsed = dedupe_shipment_records(records)
        else:
            typer.echo(
                f"Error: Unsupported file extension '{suffix}'. Use .csv or .json.",
                err=True,
            )
            raise typer.Exit(code=2)
    except LoadError as exc:
        typer.echo(f"Load error: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    if quarantine_out is not None:
        write_quarantine_csv(quarantine_out, quarantined)

    if reference_time is not None:
        try:
            ref_dt = datetime.fromisoformat(reference_time)
        except ValueError:
            typer.echo(
                "Error: --reference-time must be a valid ISO-8601 timestamp "
                "(e.g. 2026-12-22T00:00:00Z).",
                err=True,
            )
            raise typer.Exit(code=2)
    else:
        ref_dt = None
    config = AuditConfig(
        dwell_warning_hours=dwell_warning_hours,
        dwell_critical_hours=dwell_critical_hours,
        sla_grace_minutes=sla_grace_minutes,
        sla_aware_alerts=sla_aware_alerts,
    )
    summary = audit_shipments(records=records, config=config, reference_time=ref_dt)

    rendered = (
        render_json_report(summary)
        if report_format == "json"
        else render_markdown_report(summary)
    )

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(rendered, encoding="utf-8")
        status = f"Report written to {output_path} (quarantined: {len(quarantined)})"
        if dedupe_by_shipment:
            status = (
                f"Report written to {output_path} "
                f"(quarantined: {len(quarantined)}, "
                f"duplicates collapsed: {duplicates_collapsed})"
            )
        typer.echo(status)
    else:
        if dedupe_by_shipment:
            typer.echo(f"Duplicates collapsed: {duplicates_collapsed}", err=True)
        typer.echo(rendered)


if __name__ == "__main__":
    app()
