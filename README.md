# warehouse-sla-auditor

Mean dispatch metrics hide tail-end carrier bottlenecks and scanner clock skew where `dispatched_at < arrived_at`. This tool audits warehouse dwell times with deterministic P95 carrier rankings and quarantines invalid rows.

```mermaid
flowchart LR
    A[CSV / JSON Export] --> B[Preset Mapper & Quarantine]
    B --> C[Pydantic v2 SLA Engine]
    C --> D[Carrier P95 Aggregator]
    D --> E[Markdown / JSON Incident Report]
    B -.-> F[quarantine.csv]
```

## Quickstart

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\warehouse-sla-auditor audit shipments.csv --format md --out report.md
```

## Real-World Dataset Presets & Dirty-Row Quarantine

```powershell
# DataCo Supply Chain preset
.\.venv\Scripts\warehouse-sla-auditor audit data\raw\DataCoSupplyChainDataset.csv --preset dataco --quarantine-out reports\quarantine.csv --format md --out reports\dataco_audit.md

# Olist Brazilian E-Commerce preset
.\.venv\Scripts\warehouse-sla-auditor audit data\raw\olist_orders_dataset.csv --preset olist --reference-time 2018-10-18T00:00:00Z --quarantine-out reports\quarantine.csv --format md --out reports\olist_audit.md
```

Invalid rows (missing fields, clock skew, parse errors) are written to the quarantine file for later inspection.

## Real-World Stress Test (DataCo Supply Chain)

The DataCo Supply Chain dataset stores one row per order line item, repeats the same `Order Id`, `order date (DateOrders)`, and `shipping date (DateOrders)` across those items, and encodes `Same Day` as `Days for shipment (scheduled) == 0`.

```powershell
.\.venv\Scripts\warehouse-sla-auditor.exe audit data\raw\DataCoSupplyChainDataset.csv --preset dataco --dedupe-by-shipment --same-day-sla-hours 8 --quarantine-out reports\dataco_v11_quarantine.csv --format md --out reports\dataco_v11_audit.md
```

Results on the 180,519-row CSV (95.9 MB):

| Metric | v1.0.0 (line-item grain) | v1.1.0 (order grain + SLA-aware alerts) |
| :--- | ---: | ---: |
| Shipments audited | 180,519 | 65,752 unique orders (114,767 duplicate line items collapsed) |
| SLA breaches | 98,743 (54.70%) | 39,542 (60.14%) |
| Critical dwell alerts | 170,782 | 35,971 |
| Same Day breach rate | 0.00% (9,737 rows) | 100.00% (3,571 orders at 8h SLA) |
| Top 10 breach rows with unique Order Ids | 3 of 10 | 10 of 10 |

v1.0.0 counted each order line item as a separate shipment, so the same `Order Id` appeared up to five times in the report and dominated the Top 10 breach table. It also applied the global 48h critical threshold to every carrier, which flagged all 107,752 Standard Class rows as critical even though Standard Class has a 96h SLA (`Days for shipment (scheduled) == 4`). With `--sla-aware-alerts` (default on), dwell alerts are evaluated against `max(dwell threshold, sla_target_hours)`: the 23,645 Standard Class orders with 48h, 72h, or 96h dwell are reported `ok`, and only the 15,679 orders with 120h or 144h dwell are critical. Before this change, on-time 72h Standard Class orders were false critical alerts. Zero-day Same Day shipments now use `--same-day-sla-hours` (12.0h default, 8.0h in the command above) instead of a 24h fallback, so their 12h dwell is reported as a breach without raising a critical dwell alert.

| Carrier (v1.1.0) | Shipments | Breached | Breach Rate | P95 Dwell (h) | Critical |
| :--- | ---: | ---: | ---: | ---: | ---: |
| First Class | 10,079 | 10,079 | 100.00% | 48.00 | 10,079 |
| Same Day | 3,571 | 3,571 | 100.00% | 12.00 | 0 |
| Second Class | 12,778 | 10,213 | 79.93% | 144.00 | 10,213 |
| Standard Class | 39,324 | 15,679 | 39.87% | 144.00 | 15,679 |

## Verification & Local Benchmark

Measured on a 50,000-row synthetic dataset:

| Metric | Value |
|--------|-------|
| Throughput | 7,276 rows/sec |
| Elapsed time | 6.87 s |
| Peak traced memory | 126.34 MB |

Run the benchmark locally:

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\benchmark.py
```