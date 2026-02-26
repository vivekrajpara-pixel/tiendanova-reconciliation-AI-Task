"""Reconciliation orchestration service.

Coordinates the full reconciliation workflow: ingestion, matching,
discrepancy detection, notification, and persistence.
"""

import logging
import uuid
from datetime import date, datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)

from models.database import get_db, save_reconciliation_run
from models.schemas import (
    DiscrepancyType,
    NormalizedOrder,
    NormalizedSettlement,
    ReconciliationRunResponse,
    ReconciliationSummary,
)
from services.discrepancy import detect_all_discrepancies
from services.matching import match_transactions
from services.notifications import check_thresholds, send_webhook_notification


def run_reconciliation(
    orders: list[NormalizedOrder],
    settlements: list[NormalizedSettlement],
    date_range_start: Optional[date] = None,
    date_range_end: Optional[date] = None,
    db_path: Optional[str] = None,
) -> ReconciliationRunResponse:
    """
    Execute a full reconciliation run.

    1. Filter by date range if provided
    2. Match transactions across datasets
    3. Detect discrepancies
    4. Check alert thresholds
    5. Persist results to database
    6. Return structured response
    """
    run_id = str(uuid.uuid4())[:12]
    run_timestamp = datetime.now(timezone.utc)

    # Filter by date range
    if date_range_start:
        orders = [o for o in orders if o.date >= date_range_start]
        settlements = [s for s in settlements if s.date >= date_range_start]
    if date_range_end:
        orders = [o for o in orders if o.date <= date_range_end]
        settlements = [s for s in settlements if s.date <= date_range_end]

    # Step 1: Match transactions
    matches, unmatched_orders, unmatched_settlements = match_transactions(
        orders, settlements
    )

    # Step 2: Detect discrepancies
    discrepancies = detect_all_discrepancies(
        matches, unmatched_orders, unmatched_settlements, settlements
    )

    # Step 3: Calculate summary statistics
    total_orders = len(orders)
    total_settlements = len(settlements)
    matched_count = len(matches)
    match_rate = (matched_count / total_orders * 100) if total_orders > 0 else 0.0

    discrepancy_breakdown: dict[str, int] = {}
    for d in discrepancies:
        key = d.discrepancy_type.value
        discrepancy_breakdown[key] = discrepancy_breakdown.get(key, 0) + 1

    total_order_amount = sum(o.amount for o in orders)
    total_settlement_amount = sum(m.settlement_amount for m in matches)
    total_fees = sum(m.fees for m in matches)
    unmatched_order_amount = sum(o.amount for o in unmatched_orders)
    unmatched_settlement_amount = sum(s.net_amount for s in unmatched_settlements)

    # Step 4: Check thresholds and generate alerts
    alerts = check_thresholds(discrepancies)

    summary = ReconciliationSummary(
        run_id=run_id,
        run_timestamp=run_timestamp,
        date_range_start=date_range_start or (min(o.date for o in orders) if orders else date.today()),
        date_range_end=date_range_end or (max(o.date for o in orders) if orders else date.today()),
        total_orders=total_orders,
        total_settlements=total_settlements,
        matched_transactions=matched_count,
        match_rate_percent=round(match_rate, 2),
        total_discrepancies=len(discrepancies),
        discrepancy_breakdown=discrepancy_breakdown,
        total_order_amount=round(total_order_amount, 2),
        total_settlement_amount=round(total_settlement_amount, 2),
        total_fees=round(total_fees, 2),
        unmatched_order_amount=round(unmatched_order_amount, 2),
        unmatched_settlement_amount=round(unmatched_settlement_amount, 2),
        alerts=alerts,
    )

    # Step 5: Persist results
    try:
        with get_db(db_path) as conn:
            save_reconciliation_run(conn, summary, matches, discrepancies)
    except Exception as e:
        logger.error(f"Failed to persist reconciliation run {run_id}: {e}")

    # Step 6: Send notifications
    if alerts:
        send_webhook_notification(alerts, run_id)

    return ReconciliationRunResponse(
        summary=summary,
        matches=matches,
        discrepancies=discrepancies,
    )
