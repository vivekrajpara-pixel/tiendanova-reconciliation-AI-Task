"""Tests for the transaction matching engine."""

import os
import sys
from datetime import date

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.schemas import (
    Country,
    Currency,
    NormalizedOrder,
    NormalizedSettlement,
    PaymentMethod,
)
from services.matching import (
    _amount_variance_percent,
    _is_within_time_window,
    match_transactions,
)


class TestAmountVariance:
    """Tests for amount variance calculation."""

    def test_zero_variance(self):
        assert _amount_variance_percent(1000.0, 1000.0) == 0.0

    def test_small_variance(self):
        # 2% fee deducted
        result = _amount_variance_percent(1000.0, 980.0)
        assert abs(result - 2.0) < 0.01

    def test_large_variance(self):
        result = _amount_variance_percent(1000.0, 850.0)
        assert result == 15.0

    def test_zero_order_amount(self):
        assert _amount_variance_percent(0.0, 100.0) == 100.0
        assert _amount_variance_percent(0.0, 0.0) == 0.0


class TestTimeWindow:
    """Tests for settlement time window validation."""

    def test_within_window(self):
        assert _is_within_time_window(date(2025, 1, 10), date(2025, 1, 12)) is True

    def test_exact_window_boundary(self):
        assert _is_within_time_window(date(2025, 1, 10), date(2025, 1, 17)) is True

    def test_outside_window(self):
        assert _is_within_time_window(date(2025, 1, 10), date(2025, 1, 18)) is False

    def test_settlement_before_auth(self):
        assert _is_within_time_window(date(2025, 1, 15), date(2025, 1, 10)) is False

    def test_same_day(self):
        assert _is_within_time_window(date(2025, 1, 10), date(2025, 1, 10)) is True


class TestExactIDMatching:
    """Tests for Pass 1: Exact transaction ID matching."""

    def test_exact_match(self, sample_orders, sample_settlements):
        matches, unmatched_orders, unmatched_settlements = match_transactions(
            sample_orders, sample_settlements
        )
        # TXN-001, TXN-002, TXN-003 should match
        matched_txn_ids = {m.transaction_id for m in matches}
        assert "TXN-001" in matched_txn_ids
        assert "TXN-002" in matched_txn_ids
        assert "TXN-003" in matched_txn_ids

    def test_exact_match_confidence_score(self, sample_orders, sample_settlements):
        matches, _, _ = match_transactions(sample_orders, sample_settlements)
        for match in matches:
            if match.match_method == "exact_id":
                assert match.confidence_score >= 90

    def test_match_method_labeled(self, sample_orders, sample_settlements):
        matches, _, _ = match_transactions(sample_orders, sample_settlements)
        methods = {m.match_method for m in matches}
        assert "exact_id" in methods

    def test_fees_tracked(self, sample_orders, sample_settlements):
        matches, _, _ = match_transactions(sample_orders, sample_settlements)
        txn1_match = next(m for m in matches if m.transaction_id == "TXN-001")
        assert txn1_match.fees == 20.00
        assert txn1_match.settlement_amount == 980.00

    def test_days_to_settle_calculated(self, sample_orders, sample_settlements):
        matches, _, _ = match_transactions(sample_orders, sample_settlements)
        txn1_match = next(m for m in matches if m.transaction_id == "TXN-001")
        assert txn1_match.days_to_settle == 2  # Jan 10 -> Jan 12


class TestCrossReferenceMatching:
    """Tests for Pass 2: Cross-reference matching."""

    def test_match_by_provider_reference(self):
        orders = [
            NormalizedOrder(
                order_id="ORD-X1",
                transaction_id="TXN-X1",
                amount=500.0,
                currency=Currency.MXN,
                date=date(2025, 1, 10),
                payment_method=PaymentMethod.CREDIT_CARD,
                country=Country.MX,
                provider_reference="PRV-SPECIAL-1",
            )
        ]
        settlements = [
            NormalizedSettlement(
                provider_transaction_id="PRV-SPECIAL-1",
                gross_amount=500.0,
                net_amount=490.0,
                fees=10.0,
                currency=Currency.MXN,
                date=date(2025, 1, 12),
                provider_name="Stripe",
            )
        ]
        matches, unmatched_o, unmatched_s = match_transactions(orders, settlements)
        assert len(matches) == 1
        assert matches[0].match_method == "cross_reference"
        assert matches[0].order_id == "ORD-X1"

    def test_match_by_order_reference(self):
        orders = [
            NormalizedOrder(
                order_id="ORD-Y1",
                transaction_id="TXN-Y1",
                amount=1000.0,
                currency=Currency.COP,
                date=date(2025, 1, 10),
                payment_method=PaymentMethod.PSE,
                country=Country.CO,
            )
        ]
        settlements = [
            NormalizedSettlement(
                provider_transaction_id="STL-DIFF-ID",
                gross_amount=1000.0,
                net_amount=980.0,
                fees=20.0,
                currency=Currency.COP,
                date=date(2025, 1, 12),
                provider_name="PayU",
                order_reference="ORD-Y1",
            )
        ]
        matches, _, _ = match_transactions(orders, settlements)
        assert len(matches) == 1
        assert matches[0].match_method == "cross_reference"


class TestFuzzyMatching:
    """Tests for Pass 3: Fuzzy amount + time matching."""

    def test_fuzzy_match_within_tolerance(self):
        orders = [
            NormalizedOrder(
                order_id="ORD-F1",
                transaction_id="TXN-F1-NOMATCH",
                amount=1000.0,
                currency=Currency.MXN,
                date=date(2025, 1, 10),
                payment_method=PaymentMethod.CREDIT_CARD,
                country=Country.MX,
            )
        ]
        settlements = [
            NormalizedSettlement(
                provider_transaction_id="STL-F1-NOMATCH",
                gross_amount=1000.0,
                net_amount=985.0,  # 1.5% off - within 2% tolerance
                fees=15.0,
                currency=Currency.MXN,
                date=date(2025, 1, 12),
                provider_name="Stripe",
            )
        ]
        matches, unmatched_o, unmatched_s = match_transactions(orders, settlements)
        assert len(matches) == 1
        assert matches[0].match_method == "fuzzy"
        assert matches[0].confidence_score == 75

    def test_no_fuzzy_match_beyond_tolerance(self):
        """When both net and gross amounts are beyond tolerance, no match occurs."""
        orders = [
            NormalizedOrder(
                order_id="ORD-F2",
                transaction_id="TXN-F2-NOMATCH",
                amount=1000.0,
                currency=Currency.MXN,
                date=date(2025, 1, 10),
                payment_method=PaymentMethod.CREDIT_CARD,
                country=Country.MX,
            )
        ]
        settlements = [
            NormalizedSettlement(
                provider_transaction_id="STL-F2-NOMATCH",
                gross_amount=1200.0,   # gross also beyond tolerance
                net_amount=900.0,      # 10% off - beyond tolerance
                fees=300.0,
                currency=Currency.MXN,
                date=date(2025, 1, 12),
                provider_name="Stripe",
            )
        ]
        matches, unmatched_o, unmatched_s = match_transactions(orders, settlements)
        assert len(matches) == 0
        assert len(unmatched_o) == 1
        assert len(unmatched_s) == 1

    def test_fuzzy_match_via_gross_amount(self):
        """Fuzzy match should work when gross_amount is within tolerance (accounts for fees)."""
        orders = [
            NormalizedOrder(
                order_id="ORD-F2B",
                transaction_id="TXN-F2B-NOMATCH",
                amount=1000.0,
                currency=Currency.MXN,
                date=date(2025, 1, 10),
                payment_method=PaymentMethod.CREDIT_CARD,
                country=Country.MX,
            )
        ]
        settlements = [
            NormalizedSettlement(
                provider_transaction_id="STL-F2B-NOMATCH",
                gross_amount=1000.0,   # gross matches exactly
                net_amount=900.0,      # net is 10% off (fees deducted)
                fees=100.0,
                currency=Currency.MXN,
                date=date(2025, 1, 12),
                provider_name="Stripe",
            )
        ]
        matches, _, _ = match_transactions(orders, settlements)
        assert len(matches) == 1
        assert matches[0].match_method == "fuzzy"

    def test_no_cross_currency_fuzzy_match(self):
        orders = [
            NormalizedOrder(
                order_id="ORD-F3",
                transaction_id="TXN-F3",
                amount=1000.0,
                currency=Currency.MXN,
                date=date(2025, 1, 10),
                payment_method=PaymentMethod.CREDIT_CARD,
                country=Country.MX,
            )
        ]
        settlements = [
            NormalizedSettlement(
                provider_transaction_id="STL-F3",
                gross_amount=1000.0,
                net_amount=985.0,
                fees=15.0,
                currency=Currency.BRL,  # Different currency!
                date=date(2025, 1, 12),
                provider_name="PagSeguro",
            )
        ]
        matches, _, _ = match_transactions(orders, settlements)
        assert len(matches) == 0

    def test_no_match_outside_time_window(self):
        orders = [
            NormalizedOrder(
                order_id="ORD-F4",
                transaction_id="TXN-F4-DIFF",
                amount=1000.0,
                currency=Currency.MXN,
                date=date(2025, 1, 1),
                payment_method=PaymentMethod.CREDIT_CARD,
                country=Country.MX,
            )
        ]
        settlements = [
            NormalizedSettlement(
                provider_transaction_id="STL-F4-DIFF",
                gross_amount=1000.0,
                net_amount=985.0,
                fees=15.0,
                currency=Currency.MXN,
                date=date(2025, 1, 15),  # 14 days later - beyond window
                provider_name="Stripe",
            )
        ]
        matches, _, _ = match_transactions(orders, settlements)
        assert len(matches) == 0


class TestUnmatchedTracking:
    """Tests for tracking unmatched orders and settlements."""

    def test_unmatched_orders_tracked(self, sample_orders, sample_settlements):
        matches, unmatched_orders, _ = match_transactions(
            sample_orders, sample_settlements
        )
        # ORD-004 and ORD-005 have no matching settlements
        unmatched_order_ids = {o.order_id for o in unmatched_orders}
        assert "ORD-004" in unmatched_order_ids
        assert "ORD-005" in unmatched_order_ids

    def test_unmatched_settlements_tracked(self, sample_orders, sample_settlements):
        _, _, unmatched_settlements = match_transactions(
            sample_orders, sample_settlements
        )
        # ORPHAN-001 has no matching order
        unmatched_ids = {s.provider_transaction_id for s in unmatched_settlements}
        assert "ORPHAN-001" in unmatched_ids


class TestSplitPayments:
    """Tests for many-to-one (split payment) handling."""

    def test_split_payment_both_parts_match(self):
        orders = [
            NormalizedOrder(
                order_id="ORD-SPLIT",
                transaction_id="TXN-SPLIT-A",
                amount=600.0,
                currency=Currency.MXN,
                date=date(2025, 1, 10),
                payment_method=PaymentMethod.CREDIT_CARD,
                country=Country.MX,
            ),
            NormalizedOrder(
                order_id="ORD-SPLIT",
                transaction_id="TXN-SPLIT-B",
                amount=400.0,
                currency=Currency.MXN,
                date=date(2025, 1, 10),
                payment_method=PaymentMethod.DEBIT_CARD,
                country=Country.MX,
            ),
        ]
        settlements = [
            NormalizedSettlement(
                provider_transaction_id="TXN-SPLIT-A",
                gross_amount=600.0,
                net_amount=588.0,
                fees=12.0,
                currency=Currency.MXN,
                date=date(2025, 1, 12),
                provider_name="Stripe",
            ),
            NormalizedSettlement(
                provider_transaction_id="TXN-SPLIT-B",
                gross_amount=400.0,
                net_amount=392.0,
                fees=8.0,
                currency=Currency.MXN,
                date=date(2025, 1, 12),
                provider_name="Stripe",
            ),
        ]
        matches, unmatched_o, unmatched_s = match_transactions(orders, settlements)
        assert len(matches) == 2
        assert len(unmatched_o) == 0
        assert len(unmatched_s) == 0
        matched_order_ids = {m.order_id for m in matches}
        assert "ORD-SPLIT" in matched_order_ids


class TestFullDatasetMatching:
    """Integration tests using the generated test data."""

    def test_match_rate_above_85_percent(self):
        from services.ingestion import ingest_orders, ingest_settlements

        data_dir = os.path.join(os.path.dirname(__file__), "..", "data")

        with open(os.path.join(data_dir, "orders.json")) as f:
            orders, _ = ingest_orders(f.read(), "json")
        with open(os.path.join(data_dir, "settlements.json")) as f:
            settlements, _ = ingest_settlements(f.read(), "json")

        matches, unmatched_o, unmatched_s = match_transactions(orders, settlements)

        match_rate = len(matches) / len(orders) * 100
        assert match_rate >= 85, f"Match rate {match_rate:.1f}% is below 85%"

    def test_unmatched_orders_detected(self):
        from services.ingestion import ingest_orders, ingest_settlements

        data_dir = os.path.join(os.path.dirname(__file__), "..", "data")

        with open(os.path.join(data_dir, "orders.json")) as f:
            orders, _ = ingest_orders(f.read(), "json")
        with open(os.path.join(data_dir, "settlements.json")) as f:
            settlements, _ = ingest_settlements(f.read(), "json")

        _, unmatched_orders, _ = match_transactions(orders, settlements)
        assert len(unmatched_orders) >= 10, (
            f"Expected at least 10 unmatched orders, got {len(unmatched_orders)}"
        )

    def test_unmatched_settlements_detected(self):
        from services.ingestion import ingest_orders, ingest_settlements

        data_dir = os.path.join(os.path.dirname(__file__), "..", "data")

        with open(os.path.join(data_dir, "orders.json")) as f:
            orders, _ = ingest_orders(f.read(), "json")
        with open(os.path.join(data_dir, "settlements.json")) as f:
            settlements, _ = ingest_settlements(f.read(), "json")

        _, _, unmatched_settlements = match_transactions(orders, settlements)
        assert len(unmatched_settlements) >= 5, (
            f"Expected at least 5 unmatched settlements, got {len(unmatched_settlements)}"
        )
