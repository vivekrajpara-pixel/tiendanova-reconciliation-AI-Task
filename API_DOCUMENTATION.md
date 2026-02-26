# API Documentation

Base URL: `http://localhost:8000/api/v1`

Interactive docs: `http://localhost:8000/docs` (Swagger UI) or `http://localhost:8000/redoc` (ReDoc)

---

## System

### GET /health
Health check endpoint.

**Response:**
```json
{
  "status": "healthy",
  "version": "1.0.0",
  "database_connected": true
}
```

---

## Data Ingestion

### POST /ingest/orders
Upload order transactions via file (JSON or CSV).

**Parameters:**
- `file` (form-data): The file to upload
- `format` (query, optional): `"json"` (default) or `"csv"`

**Example:**
```bash
curl -X POST "http://localhost:8000/api/v1/ingest/orders?format=json" \
  -F "file=@data/orders.json"
```

**Response:**
```json
{
  "source": "orders",
  "records_ingested": 161,
  "records_rejected": 0,
  "errors": []
}
```

### POST /ingest/settlements
Upload settlement reports via file (JSON or CSV).

**Parameters:**
- `file` (form-data): The file to upload
- `format` (query, optional): `"json"` (default) or `"csv"`

**Example:**
```bash
curl -X POST "http://localhost:8000/api/v1/ingest/settlements?format=json" \
  -F "file=@data/settlements.json"
```

**Response:**
```json
{
  "source": "settlements",
  "records_ingested": 159,
  "records_rejected": 0,
  "errors": []
}
```

### POST /ingest/orders/json
Ingest orders via JSON request body.

**Body:** Array of order objects.

**Example:**
```bash
curl -X POST "http://localhost:8000/api/v1/ingest/orders/json" \
  -H "Content-Type: application/json" \
  -d '[{
    "order_id": "ORD-001",
    "transaction_id": "TXN-001",
    "order_amount": 1500.00,
    "currency": "MXN",
    "authorization_date": "2025-01-10",
    "payment_method": "CREDIT_CARD",
    "country": "MX",
    "customer_id": "CUST-001",
    "provider_reference": "PRV-001"
  }]'
```

### POST /ingest/settlements/json
Ingest settlements via JSON request body.

**Body:** Array of settlement objects.

**Example:**
```bash
curl -X POST "http://localhost:8000/api/v1/ingest/settlements/json" \
  -H "Content-Type: application/json" \
  -d '[{
    "provider_transaction_id": "TXN-001",
    "settlement_amount": 1470.00,
    "settlement_date": "2025-01-12",
    "currency": "MXN",
    "fees_deducted": 30.00,
    "provider_name": "Stripe_MX",
    "order_reference": "ORD-001",
    "country": "MX"
  }]'
```

### GET /ingest/status
Check how many records are currently loaded.

**Response:**
```json
{
  "orders_loaded": 161,
  "settlements_loaded": 159
}
```

### DELETE /ingest/clear
Clear all ingested data from memory.

**Response:**
```json
{
  "message": "Ingested data cleared",
  "orders_cleared": 161,
  "settlements_cleared": 159
}
```

---

## Reconciliation

### POST /reconciliation/run
Trigger a reconciliation run on currently ingested data.

**Query Parameters:**
- `date_start` (optional): Filter start date (YYYY-MM-DD)
- `date_end` (optional): Filter end date (YYYY-MM-DD)

**Example:**
```bash
curl -X POST "http://localhost:8000/api/v1/reconciliation/run"
```

**Response (abbreviated):**
```json
{
  "summary": {
    "run_id": "a1b2c3d4e5f6",
    "run_timestamp": "2025-01-20T15:30:00.000000+00:00",
    "date_range_start": "2025-01-10",
    "date_range_end": "2025-01-19",
    "total_orders": 161,
    "total_settlements": 159,
    "matched_transactions": 145,
    "match_rate_percent": 90.06,
    "total_discrepancies": 26,
    "discrepancy_breakdown": {
      "duplicate_settlement": 3,
      "amount_mismatch": 4,
      "order_not_settled": 12,
      "settlement_not_found": 7
    },
    "total_order_amount": 54821903.47,
    "total_settlement_amount": 53460237.89,
    "total_fees": 792145.23,
    "unmatched_order_amount": 1843291.56,
    "unmatched_settlement_amount": 582104.33,
    "alerts": [
      "ALERT: Total discrepancy value $12,345.67 USD exceeds threshold of $5,000.00 USD",
      "ALERT: 3 duplicate settlement(s) detected - investigate immediately"
    ]
  },
  "matches": [
    {
      "order_id": "ORD-ABC123",
      "transaction_id": "TXN-DEF456",
      "provider_transaction_id": "TXN-DEF456",
      "order_amount": 1500.00,
      "settlement_amount": 1470.00,
      "settlement_gross_amount": 1500.00,
      "fees": 30.00,
      "currency": "MXN",
      "country": "MX",
      "authorization_date": "2025-01-10",
      "settlement_date": "2025-01-12",
      "confidence_score": 100,
      "match_method": "exact_id",
      "amount_variance_percent": 2.0,
      "days_to_settle": 2
    }
  ],
  "discrepancies": [
    {
      "discrepancy_type": "order_not_settled",
      "order_id": "ORD-LOST123",
      "transaction_id": "TXN-LOST456",
      "expected_amount": 5000.00,
      "currency": "MXN",
      "country": "MX",
      "date": "2025-01-11",
      "details": "Order ORD-LOST123 (txn: TXN-LOST456) for 5000.0 MXN authorized on 2025-01-11 has no matching settlement. Payment method: CREDIT_CARD."
    }
  ]
}
```

### GET /reconciliation/runs
List all historical reconciliation runs.

**Response:**
```json
{
  "runs": [
    {
      "run_id": "a1b2c3d4e5f6",
      "run_timestamp": "2025-01-20T15:30:00",
      "date_range_start": "2025-01-10",
      "date_range_end": "2025-01-19",
      "matched_transactions": 145,
      "total_discrepancies": 26,
      "match_rate_percent": 90.06
    }
  ]
}
```

### GET /reconciliation/runs/{run_id}/summary
Get the summary of a specific reconciliation run.

### GET /reconciliation/runs/{run_id}/matches
Get matched transaction pairs for a run with filtering and pagination.

**Query Parameters:**
- `country` (optional): Filter by country: `MX`, `CO`, `BR`
- `match_method` (optional): Filter by method: `exact_id`, `cross_reference`, `fuzzy`
- `min_confidence` (optional): Minimum confidence score (0-100)
- `limit` (optional, default 100): Max records to return (1-1000)
- `offset` (optional, default 0): Number of records to skip

**Example:**
```bash
# All matches for Mexico with high confidence
curl "http://localhost:8000/api/v1/reconciliation/runs/{run_id}/matches?country=MX&min_confidence=100"

# Paginated results
curl "http://localhost:8000/api/v1/reconciliation/runs/{run_id}/matches?limit=20&offset=40"
```

### GET /reconciliation/runs/{run_id}/discrepancies
Get discrepancies with optional filtering and pagination.

**Query Parameters:**
- `discrepancy_type` (optional): `order_not_settled`, `settlement_not_found`, `amount_mismatch`, `duplicate_settlement`
- `country` (optional): `MX`, `CO`, `BR`
- `limit` (optional, default 100): Max records to return (1-1000)
- `offset` (optional, default 0): Number of records to skip

**Example:**
```bash
# All discrepancies
curl "http://localhost:8000/api/v1/reconciliation/runs/{run_id}/discrepancies"

# Only amount mismatches in Mexico
curl "http://localhost:8000/api/v1/reconciliation/runs/{run_id}/discrepancies?discrepancy_type=amount_mismatch&country=MX"

# Paginated
curl "http://localhost:8000/api/v1/reconciliation/runs/{run_id}/discrepancies?limit=10&offset=0"
```

### GET /reconciliation/runs/{run_id}/unmatched
Get all unmatched transactions (convenience endpoint combining order_not_settled + settlement_not_found).

**Response:**
```json
{
  "run_id": "a1b2c3d4e5f6",
  "orders_not_settled": {
    "total": 12,
    "records": [...]
  },
  "settlements_not_found": {
    "total": 7,
    "records": [...]
  }
}
```

---

## Data Formats

### Order Transaction (Input)

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| order_id | string | Yes | TiendaNova order identifier |
| transaction_id | string | Yes | Transaction identifier |
| order_amount | number | Yes | Authorization amount |
| currency | string | Yes | MXN, COP, BRL, or USD |
| authorization_date | string | Yes | YYYY-MM-DD format |
| payment_method | string | Yes | CREDIT_CARD, DEBIT_CARD, OXXO, BOLETO, PSE, BANK_TRANSFER |
| country | string | Yes | MX, CO, or BR |
| customer_id | string | No | Customer identifier |
| provider_reference | string | No | Provider's reference ID |

### Settlement Record (Input)

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| provider_transaction_id | string | Yes | Provider's transaction ID |
| settlement_amount | number | Yes | Net amount settled |
| settlement_date | string | Yes | YYYY-MM-DD format |
| currency | string | Yes | MXN, COP, BRL, or USD |
| fees_deducted | number | No | Fees taken by provider (default: 0) |
| provider_name | string | Yes | Provider name |
| order_reference | string | No | Reference back to order ID |
| country | string | No | Country code (inferred from currency if omitted) |

### Discrepancy Types

| Type | Description |
|------|-------------|
| `order_not_settled` | Order found in TiendaNova's system but no matching settlement |
| `settlement_not_found` | Settlement found in provider report but no matching order |
| `amount_mismatch` | Matched by ID but amounts differ beyond 2% tolerance |
| `duplicate_settlement` | Same transaction ID appears multiple times in settlements |

### Confidence Scores

| Score | Match Method | Meaning |
|-------|-------------|---------|
| 100 | exact_id | Exact transaction ID match, amount within tolerance |
| 90 | exact_id / cross_reference | ID matched but amount has some variance |
| 75 | fuzzy / cross_reference | Matched by amount + time window + currency |
