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