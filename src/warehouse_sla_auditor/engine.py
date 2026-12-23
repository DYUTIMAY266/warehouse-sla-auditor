"""Deterministic SLA breach and warehouse dwell-time calculation engine."""

from __future__ import annotations

from datetime import UTC, datetime

from warehouse_sla_auditor.models import (
    AuditConfig,
    AuditSummary,
    SeverityLevel,
    ShipmentFinding,
    ShipmentRecord,
)


def _normalize_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _compute_dwell_hours(record: ShipmentRecord, reference_now: datetime) -> float:
    start_dt = _normalize_utc(record.arrived_at)
    end_dt = (
        _normalize_utc(record.dispatched_at) if record.dispatched_at else reference_now
    )
    elapsed_hours = (end_dt - start_dt).total_seconds() / 3600.0
    return round(max(0.0, elapsed_hours), 4)


def _resolve_severity(
    dwell_hours: float,
    critical_threshold: float,
    warning_threshold: float,
    sla_breached: bool,
    sla_aware_alerts: bool,
    effective_sla_limit: float,
) -> SeverityLevel:
    if dwell_hours >= critical_threshold and (
        not sla_aware_alerts or dwell_hours > effective_sla_limit
    ):
        return "critical"
    if sla_breached:
        return "breach"
    if dwell_hours >= warning_threshold and (
        not sla_aware_alerts or dwell_hours > effective_sla_limit
    ):
        return "warning"
    return "ok"


def _evaluate_record(
    record: ShipmentRecord,
    config: AuditConfig,
    reference_now: datetime,
) -> ShipmentFinding:
    dwell_hours = _compute_dwell_hours(record, reference_now)
    reasons: list[str] = []
    sla_breached = False
    sla_variance_hours: float | None = None

    grace_hours = config.sla_grace_minutes / 60.0
    effective_sla_limit = record.sla_target_hours + grace_hours

    if dwell_hours > effective_sla_limit:
        sla_breached = True
        reasons.append(
            f"Dwell {dwell_hours:.2f}h exceeded SLA limit {effective_sla_limit:.2f}h"
        )

    if record.promised_by is not None:
        promised_utc = _normalize_utc(record.promised_by)
        completion_utc = (
            _normalize_utc(record.delivered_at)
            if record.delivered_at is not None
            else reference_now
        )
        variance_hours = round(
            (completion_utc - promised_utc).total_seconds() / 3600.0, 4
        )
        sla_variance_hours = variance_hours
        if variance_hours > grace_hours:
            sla_breached = True
            reasons.append(f"Delivery late by {variance_hours:.2f}h past promised_by")

    warning_threshold = config.dwell_warning_hours
    critical_threshold = config.dwell_critical_hours
    if config.sla_aware_alerts:
        warning_threshold = max(warning_threshold, record.sla_target_hours)
        critical_threshold = max(critical_threshold, record.sla_target_hours)

    severity = _resolve_severity(
        dwell_hours=dwell_hours,
        critical_threshold=critical_threshold,
        warning_threshold=warning_threshold,
        sla_breached=sla_breached,
        sla_aware_alerts=config.sla_aware_alerts,
        effective_sla_limit=effective_sla_limit,
    )
    if severity == "critical":
        reasons.append(f"Critical dwell >= {critical_threshold:.2f}h threshold")
    elif severity == "warning":
        reasons.append(f"Warning dwell >= {warning_threshold:.2f}h threshold")

    return ShipmentFinding(
        shipment_id=record.shipment_id,
        warehouse_id=record.warehouse_id,
        carrier=record.carrier,
        dwell_hours=dwell_hours,
        sla_breached=sla_breached,
        sla_variance_hours=sla_variance_hours,
        severity=severity,
        reasons=reasons,
    )


def audit_shipments(
    records: list[ShipmentRecord],
    config: AuditConfig | None = None,
    reference_time: datetime | None = None,
) -> AuditSummary:
    """Audit a sequence of shipment records deterministically."""
    active_config = config if config is not None else AuditConfig()
    now_utc = (
        _normalize_utc(reference_time)
        if reference_time is not None
        else datetime.now(UTC)
    )

    findings = [
        _evaluate_record(record=rec, config=active_config, reference_now=now_utc)
        for rec in records
    ]

    total = len(findings)
    breached_count = sum(1 for item in findings if item.sla_breached)
    warning_count = sum(1 for item in findings if item.severity == "warning")
    critical_count = sum(1 for item in findings if item.severity == "critical")

    dwells = [item.dwell_hours for item in findings]
    avg_dwell = round(sum(dwells) / total, 4) if total > 0 else 0.0
    max_dwell = round(max(dwells), 4) if total > 0 else 0.0

    return AuditSummary(
        total_shipments=total,
        breached_count=breached_count,
        warning_count=warning_count,
        critical_count=critical_count,
        avg_dwell_hours=avg_dwell,
        max_dwell_hours=max_dwell,
        findings=findings,
    )
