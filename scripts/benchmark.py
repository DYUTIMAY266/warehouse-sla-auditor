"""Local throughput and peak-memory benchmark for warehouse-sla-auditor."""

from __future__ import annotations

import csv
import tempfile
import time
import tracemalloc
from datetime import UTC, datetime, timedelta
from pathlib import Path

from warehouse_sla_auditor.analytics import aggregate_carrier_bottlenecks
from warehouse_sla_auditor.engine import audit_shipments
from warehouse_sla_auditor.loaders import load_shipments_csv_with_preset


def run_benchmark(row_count: int = 50_000) -> None:
    """Generate a realistic multi-carrier CSV batch and measure end-to-end audit throughput."""
    carriers = ["Delhivery", "Safexpress", "BlueDart", "DTDC", "XpressBees"]
    base_time = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)

    with tempfile.TemporaryDirectory() as tmp_dir:
        csv_path = Path(tmp_dir) / "bench_shipments.csv"
        with csv_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(
                [
                    "shipment_id",
                    "warehouse_id",
                    "carrier",
                    "arrived_at",
                    "dispatched_at",
                    "sla_target_hours",
                ]
            )
            for idx in range(row_count):
                arrived = base_time + timedelta(minutes=idx % 10_000)
                dwell_hours = (idx % 60) + 2
                dispatched = (
                    ""
                    if idx % 25 == 0
                    else (arrived + timedelta(hours=dwell_hours)).isoformat()
                )
                writer.writerow(
                    [
                        f"SHP-{idx:06d}",
                        f"WH-0{(idx % 4) + 1}",
                        carriers[idx % len(carriers)],
                        arrived.isoformat(),
                        dispatched,
                        24,
                    ]
                )

        tracemalloc.start()
        t0 = time.perf_counter()
        records, quarantined = load_shipments_csv_with_preset(
            csv_path, preset="canonical", quarantine_invalid=True
        )
        summary = audit_shipments(
            records, reference_time=base_time + timedelta(days=10)
        )
        bottlenecks = aggregate_carrier_bottlenecks(summary)
        elapsed = time.perf_counter() - t0
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        rows_per_sec = int(row_count / elapsed) if elapsed > 0 else row_count
        peak_mb = peak_bytes / (1024 * 1024)
        print(
            f"Audited {summary.total_shipments:,} rows "
            f"(quarantined={len(quarantined)}, breaches={summary.breached_count:,}, "
            f"carriers={len(bottlenecks)}) in {elapsed:.2f}s "
            f"({rows_per_sec:,} rows/sec, peak memory={peak_mb:.2f} MB)"
        )


if __name__ == "__main__":
    run_benchmark()
