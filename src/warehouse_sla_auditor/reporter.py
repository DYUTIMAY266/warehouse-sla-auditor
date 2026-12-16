"""Deterministic JSON and Markdown incident report formatters."""

from __future__ import annotations

import json
from typing import Any

from warehouse_sla_auditor.analytics import (
    CarrierMetrics,
    aggregate_carrier_bottlenecks,
)
from warehouse_sla_auditor.models import AuditSummary


def render_json_report(
    summary: AuditSummary,
    carrier_metrics: list[CarrierMetrics] | None = None,
) -> str:
    """Serialize audit summary and carrier bottlenecks into deterministic JSON."""
    metrics = (
        carrier_metrics
        if carrier_metrics is not None
        else aggregate_carrier_bottlenecks(summary)
    )
    payload: dict[str, Any] = {
        "summary": summary.model_dump(mode="json"),
        "carrier_bottlenecks": [m.model_dump(mode="json") for m in metrics],
    }
    return json.dumps(payload, indent=2, sort_keys=False)


def render_markdown_report(
    summary: AuditSummary,
    carrier_metrics: list[CarrierMetrics] | None = None,
    top_n_breaches: int = 10,
) -> str:
    """Render an operations-ready Markdown SLA incident report."""
    metrics = (
        carrier_metrics
        if carrier_metrics is not None
        else aggregate_carrier_bottlenecks(summary)
    )
    breach_pct = (
        round((summary.breached_count / summary.total_shipments) * 100.0, 2)
        if summary.total_shipments > 0
        else 0.0
    )

    lines: list[str] = [
        "# Warehouse SLA Audit Report",
        "",
        "## Executive Summary",
        "",
        "| Metric | Value |",
        "| :--- | ---: |",
        f"| Total Shipments | {summary.total_shipments} |",
        f"| SLA Breaches | {summary.breached_count} ({breach_pct:.2f}%) |",
        f"| Critical Dwell Alerts | {summary.critical_count} |",
        f"| Warning Dwell Alerts | {summary.warning_count} |",
        f"| Avg Dwell (hrs) | {summary.avg_dwell_hours:.2f} |",
        f"| Max Dwell (hrs) | {summary.max_dwell_hours:.2f} |",
        "",
        "## Carrier Bottlenecks",
        "",
    ]

    if metrics:
        lines.extend(
            [
                "| Carrier | Shipments | Breached | Breach Rate | Avg Dwell (h) | P95 Dwell (h) | Critical |",
                "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for m in metrics:
            lines.append(
                f"| {m.carrier} | {m.total_shipments} | {m.breached_count} "
                f"| {m.breach_rate_pct:.2f}% | {m.avg_dwell_hours:.2f} "
                f"| {m.p95_dwell_hours:.2f} | {m.critical_count} |"
            )
    else:
        lines.append("_No carrier records found._")

    breached = sorted(
        [f for f in summary.findings if f.sla_breached or f.severity == "critical"],
        key=lambda f: (-f.dwell_hours, f.shipment_id),
    )[:top_n_breaches]

    lines.extend(["", f"## Top {len(breached)} SLA Breaches / Critical Dwell", ""])
    if breached:
        lines.extend(
            [
                "| Shipment ID | Warehouse | Carrier | Dwell (h) | Severity | Reasons |",
                "| :--- | :--- | :--- | ---: | :--- | :--- |",
            ]
        )
        for item in breached:
            reason_str = "; ".join(item.reasons) if item.reasons else "-"
            lines.append(
                f"| {item.shipment_id} | {item.warehouse_id} | {item.carrier} "
                f"| {item.dwell_hours:.2f} | {item.severity} | {reason_str} |"
            )
    else:
        lines.append("_No SLA breaches detected._")

    return "\n".join(lines) + "\n"
