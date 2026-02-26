"""Tests for discrepancy detection and classification."""

import os
import sys
from datetime import date

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.schemas import (
    Country,
    Currency,
    DiscrepancyType,
    MatchResult,
    NormalizedOrder,
    NormalizedSettlement,
    PaymentMethod,
)
from services.discrepancy import (
    detect_all_discrepancies,
    detect_amount_mismatches,
    detect_duplicate_settlements,
    detect_unmatched_orders,
    detect_unmatched_settlements,
)


class TestDuplicateSettlementDetection:
    """Tests for duplicate settlement detection."""

    def test_detect_duplicates(self):
        settlements = [
            NormalizedSettlement(
                provider_transaction_id="TXN-DUP",
                gross_amount=1000.0,
                net_amount=980.0,
                fees=20.0,
                currency=Currency.MXN,
                date=date(2025, 1, 12),
                provider_name="Stripe",
                country=Country.MX,
            ),
            NormalizedSettlement(
                provider_transaction_id="TXN-DUP",
                gross_amount=1000.0,
                net_amount=980.0,
                fees=20.0,
                currency=Currency.MXN,
                date=date(2025, 1, 14),
                provider_name="Stripe",
                country=Country.MX,
            ),
            NormalizedSettlement(
                provider_transaction_id="TXN-UNIQUE",
                gross_amount=500.0,
                net_amount=490.0,
                fees=10.0,
                currency=Currency.MXN,
                date=date(2025, 1, 12),
                provider_name="Stripe",
                country=Country.MX,
            ),
        ]
        discrepancies = detect_duplicate_settlements(settlements)
        assert len(discrepancies) == 1
        assert discrepancies[0].discrepancy_type == DiscrepancyType.DUPLICATE_SETTLEMENT
        assert discrepancies[0].provider_transaction_id == "TXN-DUP"

    def test_no_duplicates(self):
        settlements = [
            NormalizedSettlement(
                provider_transaction_id="TXN-A",
                gross_amount=1000.0, net_amount=980.0, fees=20.0,
                currency=Currency.MXN, date=date(2025, 1, 12),
                provider_name="Stripe", country=Country.MX,
            ),
            NormalizedSettlement(
                provider_transaction_id="TXN-B",
                gross_amount=500.0, net_amount=490.0, fees=10.0,
                currency=Currency.MXN, date=date(2025, 1, 12),
                provider_name="Stripe", country=Country.MX,
            ),
        ]
        discrepancies = detect_duplicate_settlements(settlements)
        assert len(discrepancies) == 0

    def test_triple_duplicate(self):
        settlements = [
            NormalizedSettlement(
                provider_transaction_id="TXN-TRIP",
                gross_amount=1000.0, net_amount=980.0, fees=20.0,
                currency=Currency.BRL, date=date(2025, 1, 12 + i),
                provider_name="PagSeguro", country=Country.BR,
            )
            for i in range(3)
        ]
        discrepancies = detect_duplicate_settlements(settlements)
        assert len(discrepancies) == 1
        assert "3 times" in discrepancies[0].details


class TestAmountMismatchDetection:
    """Tests for amount mismatch detection."""

    def test_detect_mismatch_beyond_tolerance(self):
        matches = [
            MatchResult(
                order_id="ORD-1", transaction_id="TXN-1",
                provider_transaction_id="TXN-1",
                order_amount=1000.0, settlement_amount=900.0,
                settlement_gross_amount=1000.0, fees=100.0,
                currency=Currency.MXN, country=Country.MX,
                authorization_date=date(2025, 1, 10),
                settlement_date=date(2025, 1, 12),
                confidence_score=90, match_method="exact_id",
                amount_variance_percent=10.0, days_to_settle=2,
            )
        ]
        discrepancies = detect_amount_mismatches(matches)
        assert len(discrepancies) == 1
        assert discrepancies[0].discrepancy_type == DiscrepancyType.AMOUNT_MISMATCH
        assert discrepancies[0].amount_variance_percent == 10.0

    def test_no_mismatch_within_tolerance(self):
        matches = [
            MatchResult(
                order_id="ORD-1", transaction_id="TXN-1",
                provider_transaction_id="TXN-1",
                order_amount=1000.0, settlement_amount=985.0,
                settlement_gross_amount=1000.0, fees=15.0,
                currency=Currency.MXN, country=Country.MX,
                authorization_date=date(2025, 1, 10),
                settlement_date=date(2025, 1, 12),
                confidence_score=100, match_method="exact_id",
                amount_variance_percent=1.5, days_to_settle=2,
            )
        ]
        discrepancies = detect_amount_mismatches(matches)
        assert len(discrepancies) == 0


class TestUnmatchedOrderDetection:
    """Tests for unmatched order detection."""

    def test_detect_unmatched_orders(self):
        unmatched = [
            NormalizedOrder(
                order_id="ORD-LOST",
                transaction_id="TXN-LOST",
                amount=5000.0,
                currency=Currency.COP,
                date=date(2025, 1, 10),
                payment_method=PaymentMethod.PSE,
                country=Country.CO,
            )
        ]
        discrepancies = detect_unmatched_orders(unmatched)
        assert len(discrepancies) == 1
        assert discrepancies[0].discrepancy_type == DiscrepancyType.ORDER_NOT_SETTLED
        assert discrepancies[0].order_id == "ORD-LOST"
        assert discrepancies[0].expected_amount == 5000.0

    def test_empty_unmatched(self):
        discrepancies = detect_unmatched_orders([])
        assert len(discrepancies) == 0


class TestUnmatchedSettlementDetection:
    """Tests for orphan settlement detection."""

    def test_detect_orphan_settlements(self):
        unmatched = [
            NormalizedSettlement(
                provider_transaction_id="ORPHAN-X",
                gross_amount=800.0, net_amount=784.0, fees=16.0,
                currency=Currency.BRL, date=date(2025, 1, 15),
                provider_name="PagSeguro", country=Country.BR,
            )
        ]
        discrepancies = detect_unmatched_settlements(unmatched)
        assert len(discrepancies) == 1
        assert discrepancies[0].discrepancy_type == DiscrepancyType.SETTLEMENT_NOT_FOUND
        assert discrepancies[0].provider_transaction_id == "ORPHAN-X"
        assert "fraud" in discrepancies[0].details.lower() or "no matching order" in discrepancies[0].details.lower()


class TestCombinedDiscrepancyDetection:
    """Tests for the combined detect_all_discrepancies function."""

    def test_all_types_detected(self):
        matches = [
            MatchResult(
                order_id="ORD-1", transaction_id="TXN-1",
                provider_transaction_id="TXN-1",
                order_amount=1000.0, settlement_amount=850.0,
                settlement_gross_amount=1000.0, fees=150.0,
                currency=Currency.MXN, country=Country.MX,
                authorization_date=date(2025, 1, 10),
                settlement_date=date(2025, 1, 12),
                confidence_score=90, match_method="exact_id",
                amount_variance_percent=15.0, days_to_settle=2,
            )
        ]
        unmatched_orders = [
            NormalizedOrder(
                order_id="ORD-LOST", transaction_id="TXN-LOST",
                amount=500.0, currency=Currency.COP,
                date=date(2025, 1, 10),
                payment_method=PaymentMethod.PSE, country=Country.CO,
            )
        ]
        unmatched_settlements = [
            NormalizedSettlement(
                provider_transaction_id="ORPHAN-1",
                gross_amount=300.0, net_amount=294.0, fees=6.0,
                currency=Currency.BRL, date=date(2025, 1, 15),
                provider_name="PagSeguro", country=Country.BR,
            )
        ]
        all_settlements = [
            NormalizedSettlement(
                provider_transaction_id="TXN-DUP",
                gross_amount=200.0, net_amount=196.0, fees=4.0,
                currency=Currency.MXN, date=date(2025, 1, 12),
                provider_name="Stripe", country=Country.MX,
            ),
            NormalizedSettlement(
                provider_transaction_id="TXN-DUP",
                gross_amount=200.0, net_amount=196.0, fees=4.0,
                currency=Currency.MXN, date=date(2025, 1, 14),
                provider_name="Stripe", country=Country.MX,
            ),
        ]

        discrepancies = detect_all_discrepancies(
            matches, unmatched_orders, unmatched_settlements, all_settlements
        )

        types = {d.discrepancy_type for d in discrepancies}
        assert DiscrepancyType.DUPLICATE_SETTLEMENT in types
        assert DiscrepancyType.AMOUNT_MISMATCH in types
        assert DiscrepancyType.ORDER_NOT_SETTLED in types
        assert DiscrepancyType.SETTLEMENT_NOT_FOUND in types


class TestFullDatasetDiscrepancies:
    """Integration tests for discrepancy detection on generated data."""

    def _run_full_pipeline(self):
        from services.ingestion import ingest_orders, ingest_settlements
        from services.matching import match_transactions

        data_dir = os.path.join(os.path.dirname(__file__), "..", "data")

        with open(os.path.join(data_dir, "orders.json")) as f:
            orders, _ = ingest_orders(f.read(), "json")
        with open(os.path.join(data_dir, "settlements.json")) as f:
            settlements, _ = ingest_settlements(f.read(), "json")

        matches, unmatched_o, unmatched_s = match_transactions(orders, settlements)
        discrepancies = detect_all_discrepancies(
            matches, unmatched_o, unmatched_s, settlements
        )
        return discrepancies

    def test_order_not_settled_count(self):
        discrepancies = self._run_full_pipeline()
        order_not_settled = [
            d for d in discrepancies
            if d.discrepancy_type == DiscrepancyType.ORDER_NOT_SETTLED
        ]
        assert len(order_not_settled) >= 10

    def test_settlement_not_found_count(self):
        discrepancies = self._run_full_pipeline()
        settlement_not_found = [
            d for d in discrepancies
            if d.discrepancy_type == DiscrepancyType.SETTLEMENT_NOT_FOUND
        ]
        assert len(settlement_not_found) >= 5

    def test_amount_mismatch_count(self):
        discrepancies = self._run_full_pipeline()
        amount_mismatch = [
            d for d in discrepancies
            if d.discrepancy_type == DiscrepancyType.AMOUNT_MISMATCH
        ]
        assert len(amount_mismatch) >= 3

    def test_duplicate_settlement_count(self):
        discrepancies = self._run_full_pipeline()
        duplicates = [
            d for d in discrepancies
            if d.discrepancy_type == DiscrepancyType.DUPLICATE_SETTLEMENT
        ]
        assert len(duplicates) >= 2

    def test_all_discrepancy_types_present(self):
        discrepancies = self._run_full_pipeline()
        types = {d.discrepancy_type for d in discrepancies}
        assert DiscrepancyType.ORDER_NOT_SETTLED in types
        assert DiscrepancyType.SETTLEMENT_NOT_FOUND in types
        assert DiscrepancyType.AMOUNT_MISMATCH in types
        assert DiscrepancyType.DUPLICATE_SETTLEMENT in types
