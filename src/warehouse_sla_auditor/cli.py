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
    load_shipments_csv_with_preset,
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
    try:
        if suffix == ".csv":
            records, quarantined = load_shipments_csv_with_preset(
                path=input_path,
                preset=preset,
                quarantine_invalid=quarantine_out is not None,
            )
        elif suffix == ".json":
            records = load_shipments_json(input_path)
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

    ref_dt = datetime.fromisoformat(reference_time) if reference_time else None
    config = AuditConfig(
        dwell_warning_hours=dwell_warning_hours,
        dwell_critical_hours=dwell_critical_hours,
        sla_grace_minutes=sla_grace_minutes,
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
        typer.echo(f"Report written to {output_path} (quarantined: {len(quarantined)})")
    else:
        typer.echo(rendered)


if __name__ == "__main__":
    app()
