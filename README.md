# TiendaNova Payment Reconciliation Engine

Automated payment reconciliation service that matches TiendaNova's internal order records against payment provider settlement reports, identifies discrepancies, and surfaces unmatched transactions for investigation.

## Features

- **Multi-format ingestion**: CSV and JSON support for both orders and settlements
- **Multi-currency**: Handles MXN, COP, BRL, and USD transactions
- **Intelligent matching**: 3-pass algorithm (exact ID, cross-reference, fuzzy amount+time)
- **Confidence scoring**: Each match rated 75-100 based on match quality
- **Discrepancy detection**: Identifies unmatched orders, orphan settlements, amount mismatches, and duplicate settlements
- **Threshold alerts**: Automatic notifications when discrepancies exceed $5,000 USD
- **Database persistence**: SQLite storage for historical reconciliation runs
- **REST API**: Full CRUD with filtering by type, country, and date range

## Quick Start

### Prerequisites
- Python 3.10+ (tested with 3.12)

### Setup

```bash
# Clone and enter directory
cd tiendanova-reconciliation

# Create virtual environment
python3.12 -m venv venv
source venv/bin/activate  # macOS/Linux
# or: venv\Scripts\activate  # Windows

# Install dependencies
pip install -r requirements.txt

# Generate test data
python data/generate_test_data.py

# Initialize database and start server
python main.py
```

The server starts at http://localhost:8000. API docs available at http://localhost:8000/docs.

### Run Tests

```bash
source venv/bin/activate
python -m pytest tests/ -v
```

## Usage Walkthrough

### Step 1: Ingest Order Data

```bash
# Upload orders via file
curl -X POST "http://localhost:8000/api/v1/ingest/orders?format=json" \
  -F "file=@data/orders.json"

# Or via JSON body
curl -X POST "http://localhost:8000/api/v1/ingest/orders/json" \
  -H "Content-Type: application/json" \
  -d @data/orders.json
```

### Step 2: Ingest Settlement Data

```bash
curl -X POST "http://localhost:8000/api/v1/ingest/settlements?format=json" \
  -F "file=@data/settlements.json"
```

### Step 3: Run Reconciliation

```bash
# Full reconciliation
curl -X POST "http://localhost:8000/api/v1/reconciliation/run"

# With date range filter
curl -X POST "http://localhost:8000/api/v1/reconciliation/run?date_start=2025-01-10&date_end=2025-01-15"
```

### Step 4: Query Results

```bash
# List all runs
curl "http://localhost:8000/api/v1/reconciliation/runs"

# Get summary for a specific run
curl "http://localhost:8000/api/v1/reconciliation/runs/{run_id}/summary"

# Get all discrepancies
curl "http://localhost:8000/api/v1/reconciliation/runs/{run_id}/discrepancies"

# Filter by type
curl "http://localhost:8000/api/v1/reconciliation/runs/{run_id}/discrepancies?discrepancy_type=order_not_settled"

# Filter by country
curl "http://localhost:8000/api/v1/reconciliation/runs/{run_id}/discrepancies?country=MX"

# Get unmatched transactions
curl "http://localhost:8000/api/v1/reconciliation/runs/{run_id}/unmatched"
```

## Project Structure

```
tiendanova-reconciliation/
├── main.py                     # FastAPI app entry point
├── config.py                   # Configuration (tolerances, thresholds)
├── requirements.txt            # Python dependencies
├── models/
│   ├── schemas.py              # Pydantic data models
│   └── database.py             # SQLite persistence layer
├── services/
│   ├── ingestion.py            # CSV/JSON parsing & normalization
│   ├── matching.py             # 3-pass matching algorithm
│   ├── discrepancy.py          # Discrepancy detection & classification
│   ├── reconciliation.py       # Orchestration service
│   └── notifications.py        # Alert/webhook notifications
├── api/
│   └── routes.py               # REST API endpoints
├── data/
│   ├── generate_test_data.py   # Test data generator
│   ├── orders.json / .csv      # 161 order records
│   └── settlements.json / .csv # 159 settlement records
└── tests/                      # 112 tests, 94% coverage
    ├── test_ingestion.py
    ├── test_matching.py
    ├── test_discrepancy.py
    ├── test_reconciliation.py
    ├── test_api.py
    └── test_notifications.py
```

## Test Data

Generated with deterministic seed (reproducible). Contains:

| Dataset | Records | Details |
|---------|---------|---------|
| Orders | 161 | Across MX, CO, BR; includes 3 split-payment orders |
| Settlements | 159 | With 1-5 day lag, 1-3% fee deductions |

### Planted Discrepancies

| Type | Count | Description |
|------|-------|-------------|
| Order not settled | 12 | Orders with no matching settlement |
| Settlement not found | 7 | Orphan settlements (ORPHAN-prefixed IDs) |
| Amount mismatch | 4 | Matched by ID but 5-15% amount variance |
| Duplicate settlement | 3 | Same transaction ID settled multiple times |

## Configuration

Key settings in `config.py`:

| Setting | Default | Description |
|---------|---------|-------------|
| `AMOUNT_TOLERANCE_PERCENT` | 2.0 | Fuzzy match amount tolerance |
| `SETTLEMENT_WINDOW_DAYS` | 7 | Max days between auth and settlement |
| `DISCREPANCY_ALERT_THRESHOLD_USD` | 5000.0 | Alert when daily discrepancies exceed this |
| `WEBHOOK_URL` | (empty) | Optional webhook for alerts |
