"""CSV and JSON loaders for shipment audit inputs, including real-world presets."""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from warehouse_sla_auditor.models import ShipmentRecord

PresetName = Literal["canonical", "dataco", "olist"]

_DATETIME_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%m/%d/%Y %H:%M",
    "%m/%d/%Y %H:%M:%S",
    "%Y-%m-%d",
)


class LoadError(ValueError):
    """Raised when shipment input files cannot be read or validated."""


def _parse_optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.upper() in {"NULL", "NAN", "NONE"}:
        return None
    return text


def _normalize_timestamp(value: Any) -> str | None:
    text = _parse_optional_str(value)
    if text is None:
        return None
    try:
        datetime.fromisoformat(text)
        return text
    except ValueError:
        pass
    for fmt in _DATETIME_FORMATS:
        try:
            return datetime.strptime(text, fmt).isoformat()
        except ValueError:
            continue
    return None


def _map_row_by_preset(
    row: dict[str, Any], preset: PresetName, same_day_sla_hours: float = 12.0
) -> dict[str, Any]:
    if preset == "canonical":
        payload: dict[str, Any] = {
            "shipment_id": _parse_optional_str(row.get("shipment_id")) or "",
            "warehouse_id": _parse_optional_str(row.get("warehouse_id")) or "",
            "carrier": _parse_optional_str(row.get("carrier")) or "",
            "arrived_at": _normalize_timestamp(row.get("arrived_at")) or "",
            "dispatched_at": _normalize_timestamp(row.get("dispatched_at")),
            "promised_by": _normalize_timestamp(row.get("promised_by")),
            "delivered_at": _normalize_timestamp(row.get("delivered_at")),
        }
        raw_sla = _parse_optional_str(row.get("sla_target_hours"))
        if raw_sla is not None:
            payload["sla_target_hours"] = raw_sla
        return payload

    if preset == "dataco":
        raw_days = _parse_optional_str(row.get("Days for shipment (scheduled)"))
        sla_hours = 24.0
        if raw_days is not None:
            try:
                parsed_days = float(raw_days)
                if parsed_days > 0:
                    sla_hours = parsed_days * 24.0
                elif parsed_days == 0:
                    sla_hours = same_day_sla_hours
            except ValueError:
                sla_hours = 24.0

        return {
            "shipment_id": _parse_optional_str(row.get("Order Id")) or "",
            "warehouse_id": _parse_optional_str(row.get("Order Region"))
            or _parse_optional_str(row.get("Market"))
            or "WH-DATACO",
            "carrier": _parse_optional_str(row.get("Shipping Mode")) or "Unknown",
            "arrived_at": _normalize_timestamp(row.get("order date (DateOrders)"))
            or "",
            "dispatched_at": _normalize_timestamp(
                row.get("shipping date (DateOrders)")
            ),
            "sla_target_hours": sla_hours,
        }

    # olist preset
    return {
        "shipment_id": _parse_optional_str(row.get("order_id")) or "",
        "warehouse_id": _parse_optional_str(row.get("seller_id")) or "WH-OLIST",
        "carrier": _parse_optional_str(row.get("carrier")) or "Olist-Carrier",
        "arrived_at": _normalize_timestamp(row.get("order_approved_at"))
        or _normalize_timestamp(row.get("order_purchase_timestamp"))
        or "",
        "dispatched_at": _normalize_timestamp(row.get("order_delivered_carrier_date")),
        "promised_by": _normalize_timestamp(row.get("order_estimated_delivery_date")),
        "delivered_at": _normalize_timestamp(row.get("order_delivered_customer_date")),
        "sla_target_hours": 24.0,
    }


def dedupe_shipment_records(
    records: list[ShipmentRecord],
) -> tuple[list[ShipmentRecord], int]:
    """Keep the first record per shipment_id and count collapsed duplicates."""
    unique_records: list[ShipmentRecord] = []
    seen_ids: set[str] = set()
    collapsed = 0
    for record in records:
        if record.shipment_id in seen_ids:
            collapsed += 1
            continue
        seen_ids.add(record.shipment_id)
        unique_records.append(record)
    return unique_records, collapsed


def load_shipments_csv_with_preset_stats(
    path: Path,
    preset: PresetName = "canonical",
    quarantine_invalid: bool = False,
    dedupe_by_shipment: bool = False,
    same_day_sla_hours: float = 12.0,
) -> tuple[list[ShipmentRecord], list[dict[str, Any]], int]:
    """Load CSV shipments and also return the count of collapsed duplicate rows."""
    if same_day_sla_hours <= 0:
        raise LoadError("same_day_sla_hours must be greater than 0")

    resolved = path.resolve()
    if not resolved.exists() or not resolved.is_file():
        raise LoadError(f"Shipment CSV file not found: {resolved}")

    records: list[ShipmentRecord] = []
    quarantined: list[dict[str, Any]] = []

    with resolved.open("r", encoding="utf-8", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise LoadError(f"CSV file is missing a header row: {resolved}")

        for idx, row in enumerate(reader, start=2):
            payload = _map_row_by_preset(
                row, preset, same_day_sla_hours=same_day_sla_hours
            )
            try:
                records.append(ShipmentRecord.model_validate(payload))
            except ValidationError as exc:
                if quarantine_invalid:
                    quarantined.append(
                        {
                            "line_number": idx,
                            "shipment_id": payload.get("shipment_id", ""),
                            "error": "; ".join(err["msg"] for err in exc.errors()),
                        }
                    )
                else:
                    raise LoadError(
                        f"Invalid shipment row at line {idx}: {exc}"
                    ) from exc

    duplicates_collapsed = 0
    if dedupe_by_shipment:
        records, duplicates_collapsed = dedupe_shipment_records(records)

    return records, quarantined, duplicates_collapsed


def load_shipments_csv_with_preset(
    path: Path,
    preset: PresetName = "canonical",
    quarantine_invalid: bool = False,
    dedupe_by_shipment: bool = False,
    same_day_sla_hours: float = 12.0,
) -> tuple[list[ShipmentRecord], list[dict[str, Any]]]:
    """Load CSV shipments using a schema preset, optionally quarantining invalid rows."""
    records, quarantined, _ = load_shipments_csv_with_preset_stats(
        path=path,
        preset=preset,
        quarantine_invalid=quarantine_invalid,
        dedupe_by_shipment=dedupe_by_shipment,
        same_day_sla_hours=same_day_sla_hours,
    )
    return records, quarantined


def write_quarantine_csv(path: Path, quarantined: list[dict[str, Any]]) -> None:
    """Write quarantined dirty rows and validation error messages to a UTF-8 CSV."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["line_number", "shipment_id", "error"]
        )
        writer.writeheader()
        writer.writerows(quarantined)


def load_shipments_csv(path: Path) -> list[ShipmentRecord]:
    """Load and validate canonical shipment records from a UTF-8 CSV file."""
    records, _ = load_shipments_csv_with_preset(
        path=path, preset="canonical", quarantine_invalid=False
    )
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
