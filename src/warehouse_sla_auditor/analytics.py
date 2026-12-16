"""Carrier and warehouse bottleneck aggregation metrics."""

from __future__ import annotations

import math
from collections import defaultdict

from pydantic import BaseModel, Field

from warehouse_sla_auditor.models import AuditSummary, ShipmentFinding


class CarrierMetrics(BaseModel):
    """Aggregated SLA and dwell-time performance for a single carrier."""

    carrier: str
    total_shipments: int = Field(ge=0)
    breached_count: int = Field(ge=0)
    critical_count: int = Field(ge=0)
    breach_rate_pct: float = Field(ge=0.0, le=100.0)
    avg_dwell_hours: float = Field(ge=0.0)
    p95_dwell_hours: float = Field(ge=0.0)


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 4)


def aggregate_carrier_bottlenecks(summary: AuditSummary) -> list[CarrierMetrics]:
    """Compute per-carrier breach rates and P95 dwell times, worst offenders first."""
    grouped: dict[str, list[ShipmentFinding]] = defaultdict(list)
    for finding in summary.findings:
        grouped[finding.carrier].append(finding)

    results: list[CarrierMetrics] = []
    for carrier, items in grouped.items():
        total = len(items)
        breached = sum(1 for x in items if x.sla_breached)
        critical = sum(1 for x in items if x.severity == "critical")
        dwells = [x.dwell_hours for x in items]

        results.append(
            CarrierMetrics(
                carrier=carrier,
                total_shipments=total,
                breached_count=breached,
                critical_count=critical,
                breach_rate_pct=round((breached / total) * 100.0, 2) if total else 0.0,
                avg_dwell_hours=round(sum(dwells) / total, 2) if total else 0.0,
                p95_dwell_hours=round(_percentile(dwells, 95.0), 2),
            )
        )

    results.sort(
        key=lambda m: (-m.breach_rate_pct, -m.p95_dwell_hours, m.carrier.lower())
    )
    return results
