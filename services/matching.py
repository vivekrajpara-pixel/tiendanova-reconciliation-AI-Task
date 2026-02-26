"""Transaction matching engine.

Implements a multi-pass matching algorithm that pairs order transactions
with settlement records using exact ID matching, cross-reference matching,
and fuzzy amount+time matching with confidence scoring.
"""

from datetime import date, timedelta

from config import (
    AMOUNT_TOLERANCE_PERCENT,
    CONFIDENCE_EXACT_ID,
    CONFIDENCE_FUZZY_MATCH,
    CONFIDENCE_ID_AMOUNT_TOLERANCE,
    SETTLEMENT_WINDOW_DAYS,
)
from models.schemas import (
    MatchResult,
    NormalizedOrder,
    NormalizedSettlement,
)


def _amount_variance_percent(order_amount: float, settlement_amount: float) -> float:
    """Calculate percentage variance between order and settlement amounts."""
    if order_amount == 0:
        return 100.0 if settlement_amount != 0 else 0.0
    return abs(order_amount - settlement_amount) / order_amount * 100


def _is_within_time_window(
    auth_date: date, settle_date: date, window_days: int = SETTLEMENT_WINDOW_DAYS
) -> bool:
    """Check if settlement date is within the acceptable window after authorization."""
    delta = (settle_date - auth_date).days
    return 0 <= delta <= window_days


def _create_match(
    order: NormalizedOrder,
    settlement: NormalizedSettlement,
    confidence: int,
    method: str,
) -> MatchResult:
    """Create a MatchResult from an order-settlement pair."""
    # Use minimum variance between net and gross amounts.
    # Order amount is pre-fee, so comparing against gross_amount accounts for
    # legitimate fee deductions by the provider.
    variance_net = _amount_variance_percent(order.amount, settlement.net_amount)
    variance_gross = _amount_variance_percent(order.amount, settlement.gross_amount)
    variance = min(variance_net, variance_gross)
    days = (settlement.date - order.date).days
    return MatchResult(
        order_id=order.order_id,
        transaction_id=order.transaction_id,
        provider_transaction_id=settlement.provider_transaction_id,
        order_amount=order.amount,
        settlement_amount=settlement.net_amount,
        settlement_gross_amount=settlement.gross_amount,
        fees=settlement.fees,
        currency=order.currency,
        country=order.country,
        authorization_date=order.date,
        settlement_date=settlement.date,
        confidence_score=confidence,
        match_method=method,
        amount_variance_percent=round(variance, 4),
        days_to_settle=days,
    )


def match_transactions(
    orders: list[NormalizedOrder],
    settlements: list[NormalizedSettlement],
) -> tuple[list[MatchResult], list[NormalizedOrder], list[NormalizedSettlement]]:
    """
    Multi-pass matching algorithm.

    Pass 1: Exact ID match (transaction_id == provider_transaction_id)
    Pass 2: Cross-reference match (order has provider_reference matching
             settlement's provider_transaction_id, or settlement has
             order_reference matching order's order_id)
    Pass 3: Fuzzy match on amount + time window + currency

    Returns:
        - List of successful matches
        - List of unmatched orders
        - List of unmatched settlements
    """
    matches: list[MatchResult] = []
    unmatched_orders = list(orders)
    unmatched_settlements = list(settlements)

    # --- Pass 1: Exact Transaction ID Match ---
    settlement_by_txn_id: dict[str, list[NormalizedSettlement]] = {}
    for s in unmatched_settlements:
        settlement_by_txn_id.setdefault(s.provider_transaction_id, []).append(s)

    still_unmatched_orders: list[NormalizedOrder] = []
    for order in unmatched_orders:
        candidates = settlement_by_txn_id.get(order.transaction_id, [])
        matched = False
        for candidate in candidates:
            if candidate.currency == order.currency and _is_within_time_window(
                order.date, candidate.date
            ):
                # Use min of net/gross variance for consistency with _create_match
                variance_net = _amount_variance_percent(order.amount, candidate.net_amount)
                variance_gross = _amount_variance_percent(order.amount, candidate.gross_amount)
                effective_variance = min(variance_net, variance_gross)
                if effective_variance <= AMOUNT_TOLERANCE_PERCENT:
                    confidence = CONFIDENCE_EXACT_ID
                else:
                    confidence = CONFIDENCE_ID_AMOUNT_TOLERANCE

                match = _create_match(order, candidate, confidence, "exact_id")
                matches.append(match)
                # Remove from available settlements
                candidates.remove(candidate)
                if not candidates:
                    del settlement_by_txn_id[order.transaction_id]
                matched = True
                break

        if not matched:
            still_unmatched_orders.append(order)

    unmatched_orders = still_unmatched_orders
    # Rebuild unmatched settlements list
    unmatched_settlements = [
        s for group in settlement_by_txn_id.values() for s in group
    ]

    # --- Pass 2: Cross-Reference Match ---
    # Match by order.provider_reference == settlement.provider_transaction_id
    # or settlement.order_reference == order.order_id
    settlement_by_txn_id_2: dict[str, list[NormalizedSettlement]] = {}
    for s in unmatched_settlements:
        settlement_by_txn_id_2.setdefault(s.provider_transaction_id, []).append(s)

    settlement_by_order_ref: dict[str, list[NormalizedSettlement]] = {}
    for s in unmatched_settlements:
        if s.order_reference:
            settlement_by_order_ref.setdefault(s.order_reference, []).append(s)

    still_unmatched_orders = []
    matched_settlement_ids: set[str] = set()

    for order in unmatched_orders:
        candidate = None

        # Try provider_reference -> provider_transaction_id
        if order.provider_reference:
            candidates = settlement_by_txn_id_2.get(order.provider_reference, [])
            for c in candidates:
                if (
                    c.provider_transaction_id not in matched_settlement_ids
                    and c.currency == order.currency
                    and _is_within_time_window(order.date, c.date)
                ):
                    candidate = c
                    break

        # Try settlement.order_reference -> order.order_id
        if not candidate:
            candidates = settlement_by_order_ref.get(order.order_id, [])
            for c in candidates:
                if (
                    c.provider_transaction_id not in matched_settlement_ids
                    and c.currency == order.currency
                    and _is_within_time_window(order.date, c.date)
                ):
                    candidate = c
                    break

        if candidate:
            variance_net = _amount_variance_percent(order.amount, candidate.net_amount)
            variance_gross = _amount_variance_percent(order.amount, candidate.gross_amount)
            effective_variance = min(variance_net, variance_gross)
            if effective_variance <= AMOUNT_TOLERANCE_PERCENT:
                confidence = CONFIDENCE_ID_AMOUNT_TOLERANCE
            else:
                confidence = CONFIDENCE_FUZZY_MATCH

            match = _create_match(order, candidate, confidence, "cross_reference")
            matches.append(match)
            matched_settlement_ids.add(candidate.provider_transaction_id)
        else:
            still_unmatched_orders.append(order)

    unmatched_orders = still_unmatched_orders
    unmatched_settlements = [
        s
        for s in unmatched_settlements
        if s.provider_transaction_id not in matched_settlement_ids
    ]

    # --- Pass 3: Fuzzy Match (Amount + Time Window + Currency) ---
    still_unmatched_orders = []
    remaining_settlements = list(unmatched_settlements)

    for order in unmatched_orders:
        best_match: NormalizedSettlement | None = None
        best_variance = float("inf")

        for settlement in remaining_settlements:
            # Must be same currency
            if settlement.currency != order.currency:
                continue
            # Must be within time window
            if not _is_within_time_window(order.date, settlement.date):
                continue
            # Check amount tolerance (compare against gross amount to account for fees)
            variance_net = _amount_variance_percent(order.amount, settlement.net_amount)
            variance_gross = _amount_variance_percent(
                order.amount, settlement.gross_amount
            )
            variance = min(variance_net, variance_gross)

            if variance <= AMOUNT_TOLERANCE_PERCENT and variance < best_variance:
                best_match = settlement
                best_variance = variance

        if best_match:
            match = _create_match(
                order, best_match, CONFIDENCE_FUZZY_MATCH, "fuzzy"
            )
            matches.append(match)
            remaining_settlements.remove(best_match)
        else:
            still_unmatched_orders.append(order)

    unmatched_orders = still_unmatched_orders
    unmatched_settlements = remaining_settlements

    return matches, unmatched_orders, unmatched_settlements
