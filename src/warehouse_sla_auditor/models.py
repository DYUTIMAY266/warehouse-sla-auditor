"""Pydantic v2 schemas for shipment records, SLA thresholds, and audit results."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

SeverityLevel = Literal["ok", "warning", "breach", "critical"]


class AuditConfig(BaseModel):
    """Thresholds governing warehouse dwell anomalies and SLA breaches."""

    dwell_warning_hours: float = Field(default=24.0, gt=0.0)
    dwell_critical_hours: float = Field(default=48.0, gt=0.0)
    sla_grace_minutes: float = Field(default=0.0, ge=0.0)
    sla_aware_alerts: bool = True

    @model_validator(mode="after")
    def _validate_thresholds(self) -> AuditConfig:
        if self.dwell_critical_hours < self.dwell_warning_hours:
            raise ValueError(
                "dwell_critical_hours must be greater than or equal to dwell_warning_hours"
            )
        return self


class ShipmentRecord(BaseModel):
    """Normalized warehouse and shipment event record."""

    shipment_id: str = Field(min_length=1, max_length=120)
    warehouse_id: str = Field(min_length=1, max_length=64)
    carrier: str = Field(min_length=1, max_length=120)
    arrived_at: datetime
    dispatched_at: datetime | None = None
    promised_by: datetime | None = None
    delivered_at: datetime | None = None
    sla_target_hours: float = Field(default=24.0, gt=0.0)

    @model_validator(mode="after")
    def _validate_chronology(self) -> ShipmentRecord:
        if self.dispatched_at is not None and self.dispatched_at < self.arrived_at:
            raise ValueError("dispatched_at cannot be earlier than arrived_at")
        if self.delivered_at is not None and self.delivered_at < self.arrived_at:
            raise ValueError("delivered_at cannot be earlier than arrived_at")
        return self


class ShipmentFinding(BaseModel):
    """Audit evaluation result for a single shipment."""

    shipment_id: str
    warehouse_id: str
    carrier: str
    dwell_hours: float = Field(ge=0.0)
    sla_breached: bool
    sla_variance_hours: float | None = None
    severity: SeverityLevel
    reasons: list[str] = Field(default_factory=list)


class AuditSummary(BaseModel):
    """Aggregate metrics across an audited shipment batch."""

    total_shipments: int = Field(ge=0)
    breached_count: int = Field(ge=0)
    warning_count: int = Field(ge=0)
    critical_count: int = Field(ge=0)
    avg_dwell_hours: float = Field(ge=0.0)
    max_dwell_hours: float = Field(ge=0.0)
    findings: list[ShipmentFinding] = Field(default_factory=list)
