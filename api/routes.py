"""FastAPI routes for the reconciliation engine."""

import json
import logging
from datetime import date
from typing import Optional

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from pydantic import BaseModel

from config import APP_VERSION
from models.database import (
    get_db,
    get_run_discrepancies,
    get_run_matches,
    get_run_summary,
    list_runs,
)
from models.schemas import (
    Country,
    Discrepancy,
    DiscrepancyListResponse,
    DiscrepancyType,
    HealthResponse,
    IngestionResponse,
    MatchResult,
    NormalizedOrder,
    NormalizedSettlement,
    ReconciliationRunResponse,
    ReconciliationSummary,
)
from services.ingestion import ingest_orders, ingest_settlements
from services.reconciliation import run_reconciliation

logger = logging.getLogger(__name__)

router = APIRouter()

# In-memory data stores for ingested data (per-session)
_orders_store: list[NormalizedOrder] = []
_settlements_store: list[NormalizedSettlement] = []


def get_orders_store() -> list[NormalizedOrder]:
    return _orders_store


def get_settlements_store() -> list[NormalizedSettlement]:
    return _settlements_store


def clear_stores():
    _orders_store.clear()
    _settlements_store.clear()


# --- Response Models ---


class IngestionStatusResponse(BaseModel):
    orders_loaded: int
    settlements_loaded: int


class ClearResponse(BaseModel):
    message: str
    orders_cleared: int
    settlements_cleared: int


class RunListResponse(BaseModel):
    runs: list[dict]


class MatchListResponse(BaseModel):
    run_id: str
    total: int
    offset: int
    limit: int
    matches: list[dict]


class UnmatchedResponse(BaseModel):
    run_id: str
    orders_not_settled: dict
    settlements_not_found: dict


# --- Health Check ---


@router.get("/health", response_model=HealthResponse, tags=["System"])
async def health_check():
    """Check service health and database connectivity."""
    db_connected = False
    try:
        with get_db() as conn:
            conn.execute("SELECT 1")
            db_connected = True
    except Exception:
        pass

    return HealthResponse(
        status="healthy",
        version=APP_VERSION,
        database_connected=db_connected,
    )


# --- Data Ingestion ---


@router.post("/ingest/orders", response_model=IngestionResponse, tags=["Ingestion"])
async def ingest_orders_endpoint(
    file: UploadFile = File(...),
    format: str = Query("json", description="File format: 'json' or 'csv'"),
):
    """
    Ingest order transactions from TiendaNova's order system.

    Upload a JSON or CSV file containing order transaction records.
    Records are normalized and stored for reconciliation.
    """
    content = await file.read()
    data = content.decode("utf-8")

    orders, errors = ingest_orders(data, format)
    _orders_store.extend(orders)

    return IngestionResponse(
        source="orders",
        records_ingested=len(orders),
        records_rejected=len(errors),
        errors=errors[:50],
    )


@router.post(
    "/ingest/settlements", response_model=IngestionResponse, tags=["Ingestion"]
)
async def ingest_settlements_endpoint(
    file: UploadFile = File(...),
    format: str = Query("json", description="File format: 'json' or 'csv'"),
):
    """
    Ingest settlement reports from payment providers.

    Upload a JSON or CSV file containing settlement records.
    Records are normalized and stored for reconciliation.
    """
    content = await file.read()
    data = content.decode("utf-8")

    settlements, errors = ingest_settlements(data, format)
    _settlements_store.extend(settlements)

    return IngestionResponse(
        source="settlements",
        records_ingested=len(settlements),
        records_rejected=len(errors),
        errors=errors[:50],
    )


@router.post("/ingest/orders/json", response_model=IngestionResponse, tags=["Ingestion"])
async def ingest_orders_json_body(records: list[dict]):
    """
    Ingest order transactions via JSON request body.

    Send an array of order transaction objects directly in the request body.
    """
    orders, errors = ingest_orders(json.dumps(records), "json")
    _orders_store.extend(orders)

    return IngestionResponse(
        source="orders",
        records_ingested=len(orders),
        records_rejected=len(errors),
        errors=errors[:50],
    )


@router.post(
    "/ingest/settlements/json", response_model=IngestionResponse, tags=["Ingestion"]
)
async def ingest_settlements_json_body(records: list[dict]):
    """
    Ingest settlement records via JSON request body.

    Send an array of settlement record objects directly in the request body.
    """
    settlements, errors = ingest_settlements(json.dumps(records), "json")
    _settlements_store.extend(settlements)

    return IngestionResponse(
        source="settlements",
        records_ingested=len(settlements),
        records_rejected=len(errors),
        errors=errors[:50],
    )


@router.delete("/ingest/clear", response_model=ClearResponse, tags=["Ingestion"])
async def clear_ingested_data():
    """Clear all ingested data from memory."""
    count_orders = len(_orders_store)
    count_settlements = len(_settlements_store)
    clear_stores()
    return ClearResponse(
        message="Ingested data cleared",
        orders_cleared=count_orders,
        settlements_cleared=count_settlements,
    )


@router.get("/ingest/status", response_model=IngestionStatusResponse, tags=["Ingestion"])
async def ingestion_status():
    """Get current ingestion status (number of records loaded)."""
    return IngestionStatusResponse(
        orders_loaded=len(_orders_store),
        settlements_loaded=len(_settlements_store),
    )


# --- Reconciliation ---


@router.post(
    "/reconciliation/run",
    response_model=ReconciliationRunResponse,
    tags=["Reconciliation"],
)
async def trigger_reconciliation(
    date_start: Optional[date] = Query(
        None, description="Start date for reconciliation (YYYY-MM-DD)"
    ),
    date_end: Optional[date] = Query(
        None, description="End date for reconciliation (YYYY-MM-DD)"
    ),
):
    """
    Trigger a reconciliation run on ingested data.

    Matches order transactions against settlement records and identifies discrepancies.
    Optionally filter by date range. Results are persisted for future queries.
    """
    if not _orders_store:
        raise HTTPException(
            status_code=400,
            detail="No order data ingested. Upload orders first via /ingest/orders.",
        )
    if not _settlements_store:
        raise HTTPException(
            status_code=400,
            detail="No settlement data ingested. Upload settlements first via /ingest/settlements.",
        )

    result = run_reconciliation(
        orders=list(_orders_store),
        settlements=list(_settlements_store),
        date_range_start=date_start,
        date_range_end=date_end,
    )

    return result


# --- Query Results ---


@router.get(
    "/reconciliation/runs",
    response_model=RunListResponse,
    tags=["Reconciliation"],
)
async def list_reconciliation_runs():
    """List all historical reconciliation runs."""
    try:
        with get_db() as conn:
            runs = list_runs(conn)
        return RunListResponse(runs=runs)
    except Exception as e:
        logger.error(f"Failed to list runs: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve runs")


@router.get(
    "/reconciliation/runs/{run_id}/summary",
    response_model=ReconciliationSummary,
    tags=["Reconciliation"],
)
async def get_reconciliation_summary(run_id: str):
    """Get the summary for a specific reconciliation run."""
    try:
        with get_db() as conn:
            summary = get_run_summary(conn, run_id)
        if not summary:
            raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
        return ReconciliationSummary(
            run_id=summary["run_id"],
            run_timestamp=summary["run_timestamp"],
            date_range_start=summary["date_range_start"],
            date_range_end=summary["date_range_end"],
            total_orders=summary["total_orders"],
            total_settlements=summary["total_settlements"],
            matched_transactions=summary["matched_transactions"],
            match_rate_percent=summary["match_rate_percent"],
            total_discrepancies=summary["total_discrepancies"],
            discrepancy_breakdown=summary["discrepancy_breakdown"],
            total_order_amount=summary["total_order_amount"],
            total_settlement_amount=summary["total_settlement_amount"],
            total_fees=summary["total_fees"],
            unmatched_order_amount=summary["unmatched_order_amount"],
            unmatched_settlement_amount=summary["unmatched_settlement_amount"],
            alerts=summary["alerts"],
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get summary for run {run_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve run summary")


@router.get(
    "/reconciliation/runs/{run_id}/matches",
    response_model=MatchListResponse,
    tags=["Reconciliation"],
)
async def get_reconciliation_matches(
    run_id: str,
    country: Optional[str] = Query(None, description="Filter by country: MX, CO, BR"),
    match_method: Optional[str] = Query(
        None, description="Filter by match method: exact_id, cross_reference, fuzzy"
    ),
    min_confidence: Optional[int] = Query(
        None, ge=0, le=100, description="Minimum confidence score (0-100)"
    ),
    limit: int = Query(100, ge=1, le=1000, description="Max records to return"),
    offset: int = Query(0, ge=0, description="Number of records to skip"),
):
    """Get matched transactions for a reconciliation run with filtering and pagination."""
    try:
        with get_db() as conn:
            all_matches = get_run_matches(conn, run_id)

        # Apply filters
        filtered = all_matches
        if country:
            filtered = [m for m in filtered if m.get("country") == country]
        if match_method:
            filtered = [m for m in filtered if m.get("match_method") == match_method]
        if min_confidence is not None:
            filtered = [
                m for m in filtered if m.get("confidence_score", 0) >= min_confidence
            ]

        # Apply pagination
        total = len(filtered)
        paginated = filtered[offset : offset + limit]

        return MatchListResponse(
            run_id=run_id,
            total=total,
            offset=offset,
            limit=limit,
            matches=paginated,
        )
    except Exception as e:
        logger.error(f"Failed to get matches for run {run_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve matches")


@router.get(
    "/reconciliation/runs/{run_id}/discrepancies",
    response_model=DiscrepancyListResponse,
    tags=["Reconciliation"],
)
async def get_reconciliation_discrepancies(
    run_id: str,
    discrepancy_type: Optional[str] = Query(
        None,
        description="Filter by type: order_not_settled, settlement_not_found, amount_mismatch, duplicate_settlement",
    ),
    country: Optional[str] = Query(None, description="Filter by country: MX, CO, BR"),
    limit: int = Query(100, ge=1, le=1000, description="Max records to return"),
    offset: int = Query(0, ge=0, description="Number of records to skip"),
):
    """Get discrepancies for a reconciliation run with optional filtering and pagination."""
    try:
        with get_db() as conn:
            discrepancies_raw = get_run_discrepancies(
                conn, run_id, discrepancy_type, country
            )

        # Apply pagination
        total = len(discrepancies_raw)
        paginated = discrepancies_raw[offset : offset + limit]

        discrepancies = []
        for d in paginated:
            discrepancies.append(
                Discrepancy(
                    discrepancy_type=DiscrepancyType(d["discrepancy_type"]),
                    order_id=d.get("order_id"),
                    transaction_id=d.get("transaction_id"),
                    provider_transaction_id=d.get("provider_transaction_id"),
                    expected_amount=d.get("expected_amount"),
                    actual_amount=d.get("actual_amount"),
                    currency=d.get("currency"),
                    country=d.get("country"),
                    date=d.get("date"),
                    details=d.get("details", ""),
                    amount_variance_percent=d.get("amount_variance_percent"),
                )
            )

        filters = {}
        if discrepancy_type:
            filters["discrepancy_type"] = discrepancy_type
        if country:
            filters["country"] = country

        return DiscrepancyListResponse(
            total=total,
            discrepancies=discrepancies,
            filters_applied=filters,
        )
    except Exception as e:
        logger.error(f"Failed to get discrepancies for run {run_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve discrepancies")


# --- Unmatched Transactions Convenience Endpoint ---


@router.get(
    "/reconciliation/runs/{run_id}/unmatched",
    response_model=UnmatchedResponse,
    tags=["Reconciliation"],
)
async def get_unmatched_transactions(
    run_id: str,
    country: Optional[str] = Query(None, description="Filter by country: MX, CO, BR"),
):
    """Get all unmatched transactions (orders without settlement + settlements without orders)."""
    try:
        with get_db() as conn:
            order_not_settled = get_run_discrepancies(
                conn, run_id, "order_not_settled", country
            )
            settlement_not_found = get_run_discrepancies(
                conn, run_id, "settlement_not_found", country
            )

        return UnmatchedResponse(
            run_id=run_id,
            orders_not_settled={
                "total": len(order_not_settled),
                "records": order_not_settled,
            },
            settlements_not_found={
                "total": len(settlement_not_found),
                "records": settlement_not_found,
            },
        )
    except Exception as e:
        logger.error(f"Failed to get unmatched for run {run_id}: {e}")
        raise HTTPException(
            status_code=500, detail="Failed to retrieve unmatched transactions"
        )
