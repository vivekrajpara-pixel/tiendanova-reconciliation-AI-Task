"""Discrepancy detection and classification service.

Analyzes matching results to identify and categorize discrepancies:
- Orders not settled (potential revenue loss)
- Settlements without matching orders (potential fraud/corruption)
- Amount mismatches beyond tolerance
- Duplicate settlements
"""

from collections import Counter

from config import AMOUNT_TOLERANCE_PERCENT
from models.schemas import (
    Discrepancy,
    DiscrepancyType,
    MatchResult,
    NormalizedOrder,
    NormalizedSettlement,
)


def detect_duplicate_settlements(
    settlements: list[NormalizedSettlement],
) -> list[Discrepancy]:
    """Detect duplicate settlement records (same provider_transaction_id appearing multiple times)."""
    discrepancies: list[Discrepancy] = []
    id_counts = Counter(s.provider_transaction_id for s in settlements)

    seen_ids: set[str] = set()
    for s in settlements:
        if id_counts[s.provider_transaction_id] > 1 and s.provider_transaction_id not in seen_ids:
            seen_ids.add(s.provider_transaction_id)
            count = id_counts[s.provider_transaction_id]
            discrepancies.append(
                Discrepancy(
                    discrepancy_type=DiscrepancyType.DUPLICATE_SETTLEMENT,
                    provider_transaction_id=s.provider_transaction_id,
                    expected_amount=s.net_amount,
                    actual_amount=s.net_amount * count,
                    currency=s.currency,
                    country=s.country,
                    date=s.date,
                    details=(
                        f"Settlement {s.provider_transaction_id} appears {count} times "
                        f"in settlement report. Provider: {s.provider_name}. "
                        f"Each instance: {s.net_amount} {s.currency.value}."
                    ),
                )
            )
    return discrepancies


def detect_amount_mismatches(
    matches: list[MatchResult],
    tolerance_percent: float = AMOUNT_TOLERANCE_PERCENT,
) -> list[Discrepancy]:
    """Detect matched transactions where amounts differ beyond tolerance."""
    discrepancies: list[Discrepancy] = []
    for match in matches:
        if match.amount_variance_percent > tolerance_percent:
            discrepancies.append(
                Discrepancy(
                    discrepancy_type=DiscrepancyType.AMOUNT_MISMATCH,
                    order_id=match.order_id,
                    transaction_id=match.transaction_id,
                    provider_transaction_id=match.provider_transaction_id,
                    expected_amount=match.order_amount,
                    actual_amount=match.settlement_amount,
                    currency=match.currency,
                    country=match.country,
                    date=match.settlement_date,
                    details=(
                        f"Order amount {match.order_amount} {match.currency.value} vs "
                        f"settlement amount {match.settlement_amount} {match.currency.value}. "
                        f"Variance: {match.amount_variance_percent:.2f}% "
                        f"(tolerance: {tolerance_percent}%). "
                        f"Fees: {match.fees} {match.currency.value}."
                    ),
                    amount_variance_percent=match.amount_variance_percent,
                )
            )
    return discrepancies


def detect_unmatched_orders(
    unmatched_orders: list[NormalizedOrder],
) -> list[Discrepancy]:
    """Flag orders that have no matching settlement (potential revenue loss)."""
    discrepancies: list[Discrepancy] = []
    for order in unmatched_orders:
        discrepancies.append(
            Discrepancy(
                discrepancy_type=DiscrepancyType.ORDER_NOT_SETTLED,
                order_id=order.order_id,
                transaction_id=order.transaction_id,
                expected_amount=order.amount,
                currency=order.currency,
                country=order.country,
                date=order.date,
                details=(
                    f"Order {order.order_id} (txn: {order.transaction_id}) "
                    f"for {order.amount} {order.currency.value} authorized on "
                    f"{order.date.isoformat()} has no matching settlement. "
                    f"Payment method: {order.payment_method.value}."
                ),
            )
        )
    return discrepancies


def detect_unmatched_settlements(
    unmatched_settlements: list[NormalizedSettlement],
) -> list[Discrepancy]:
    """Flag settlements with no matching order (potential fraud/data corruption)."""
    discrepancies: list[Discrepancy] = []
    for s in unmatched_settlements:
        discrepancies.append(
            Discrepancy(
                discrepancy_type=DiscrepancyType.SETTLEMENT_NOT_FOUND,
                provider_transaction_id=s.provider_transaction_id,
                actual_amount=s.net_amount,
                currency=s.currency,
                country=s.country,
                date=s.date,
                details=(
                    f"Settlement {s.provider_transaction_id} for "
                    f"{s.net_amount} {s.currency.value} from {s.provider_name} "
                    f"on {s.date.isoformat()} has no matching order. "
                    f"Possible fraud or data sync issue."
                ),
            )
        )
    return discrepancies


def detect_all_discrepancies(
    matches: list[MatchResult],
    unmatched_orders: list[NormalizedOrder],
    unmatched_settlements: list[NormalizedSettlement],
    all_settlements: list[NormalizedSettlement],
) -> list[Discrepancy]:
    """Run all discrepancy detection checks and return combined results."""
    discrepancies: list[Discrepancy] = []

    # Detect duplicates first so we can exclude them from settlement_not_found
    duplicate_discrepancies = detect_duplicate_settlements(all_settlements)
    discrepancies.extend(duplicate_discrepancies)

    # Collect IDs already flagged as duplicates to avoid double-counting
    duplicate_txn_ids: set[str] = set()
    for d in duplicate_discrepancies:
        if d.provider_transaction_id:
            duplicate_txn_ids.add(d.provider_transaction_id)

    discrepancies.extend(detect_amount_mismatches(matches))
    discrepancies.extend(detect_unmatched_orders(unmatched_orders))

    # Exclude duplicate settlement IDs from "settlement not found" to avoid double-counting
    filtered_unmatched = [
        s for s in unmatched_settlements
        if s.provider_transaction_id not in duplicate_txn_ids
    ]
    discrepancies.extend(detect_unmatched_settlements(filtered_unmatched))

    return discrepancies
