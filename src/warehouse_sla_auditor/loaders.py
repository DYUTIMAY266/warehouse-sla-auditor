"""CSV and JSON loaders for shipment audit inputs."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from warehouse_sla_auditor.models import ShipmentRecord


class LoadError(ValueError):
    """Raised when shipment input files cannot be read or validated."""


def _parse_optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def load_shipments_csv(path: Path) -> list[ShipmentRecord]:
    """Load and validate shipment records from a UTF-8 CSV file."""
    resolved = path.resolve()
    if not resolved.exists() or not resolved.is_file():
        raise LoadError(f"Shipment CSV file not found: {resolved}")

    with resolved.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise LoadError(f"CSV file is missing a header row: {resolved}")

        records: list[ShipmentRecord] = []
        for idx, row in enumerate(reader, start=2):
            payload: dict[str, Any] = {
                "shipment_id": _parse_optional_str(row.get("shipment_id")) or "",
                "warehouse_id": _parse_optional_str(row.get("warehouse_id")) or "",
                "carrier": _parse_optional_str(row.get("carrier")) or "",
                "arrived_at": _parse_optional_str(row.get("arrived_at")) or "",
                "dispatched_at": _parse_optional_str(row.get("dispatched_at")),
                "promised_by": _parse_optional_str(row.get("promised_by")),
                "delivered_at": _parse_optional_str(row.get("delivered_at")),
            }
            raw_sla = _parse_optional_str(row.get("sla_target_hours"))
            if raw_sla is not None:
                payload["sla_target_hours"] = raw_sla

            try:
                records.append(ShipmentRecord.model_validate(payload))
            except ValidationError as exc:
                raise LoadError(f"Invalid shipment row at line {idx}: {exc}") from exc

    return records


def load_shipments_json(path: Path) -> list[ShipmentRecord]:
    """Load and validate shipment records from a UTF-8 JSON list file."""
    resolved = path.resolve()
    if not resolved.exists() or not resolved.is_file():
        raise LoadError(f"Shipment JSON file not found: {resolved}")

    try:
        raw_data = json.loads(resolved.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise LoadError(f"Malformed JSON in {resolved}: {exc}") from exc

    if not isinstance(raw_data, list):
        raise LoadError("Shipment JSON root must be a JSON array of objects")

    records: list[ShipmentRecord] = []
    for idx, item in enumerate(raw_data):
        if not isinstance(item, dict):
            raise LoadError(f"Shipment entry at index {idx} must be a JSON object")
        try:
            records.append(ShipmentRecord.model_validate(item))
        except ValidationError as exc:
            raise LoadError(f"Invalid shipment record at index {idx}: {exc}") from exc

    return records
