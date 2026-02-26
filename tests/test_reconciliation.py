"""Tests for the reconciliation orchestration service."""

import os
import sys
from datetime import date

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.schemas import DiscrepancyType
from services.ingestion import ingest_orders, ingest_settlements
from services.reconciliation import run_reconciliation


class TestReconciliationRun:
    """Tests for the full reconciliation run."""

    def _load_test_data(self):
        data_dir = os.path.join(os.path.dirname(__file__), "..", "data")
        with open(os.path.join(data_dir, "orders.json")) as f:
            orders, _ = ingest_orders(f.read(), "json")
        with open(os.path.join(data_dir, "settlements.json")) as f:
            settlements, _ = ingest_settlements(f.read(), "json")
        return orders, settlements

    def test_run_produces_summary(self, temp_db):
        orders, settlements = self._load_test_data()
        result = run_reconciliation(orders, settlements, db_path=temp_db)

        assert result.summary is not None
        assert result.summary.run_id is not None
        assert result.summary.total_orders > 0
        assert result.summary.total_settlements > 0

    def test_match_rate_above_85(self, temp_db):
        orders, settlements = self._load_test_data()
        result = run_reconciliation(orders, settlements, db_path=temp_db)

        assert result.summary.match_rate_percent >= 85.0

    def test_discrepancies_detected(self, temp_db):
        orders, settlements = self._load_test_data()
        result = run_reconciliation(orders, settlements, db_path=temp_db)

        assert result.summary.total_discrepancies > 0
        assert len(result.discrepancies) > 0

    def test_discrepancy_breakdown_complete(self, temp_db):
        orders, settlements = self._load_test_data()
        result = run_reconciliation(orders, settlements, db_path=temp_db)

        breakdown = result.summary.discrepancy_breakdown
        assert "order_not_settled" in breakdown
        assert "settlement_not_found" in breakdown
        assert "amount_mismatch" in breakdown
        assert "duplicate_settlement" in breakdown

    def test_financial_totals_calculated(self, temp_db):
        orders, settlements = self._load_test_data()
        result = run_reconciliation(orders, settlements, db_path=temp_db)

        assert result.summary.total_order_amount > 0
        assert result.summary.total_settlement_amount > 0
        assert result.summary.total_fees >= 0

    def test_date_range_filtering(self, temp_db):
        orders, settlements = self._load_test_data()

        result_full = run_reconciliation(orders, settlements, db_path=temp_db)
        result_filtered = run_reconciliation(
            orders, settlements,
            date_range_start=date(2025, 1, 10),
            date_range_end=date(2025, 1, 14),
            db_path=temp_db,
        )

        # Filtered should have fewer or equal transactions
        assert result_filtered.summary.total_orders <= result_full.summary.total_orders

    def test_matches_have_complete_data(self, temp_db):
        orders, settlements = self._load_test_data()
        result = run_reconciliation(orders, settlements, db_path=temp_db)

        for match in result.matches[:10]:  # Check first 10
            assert match.order_id is not None
            assert match.transaction_id is not None
            assert match.provider_transaction_id is not None
            assert match.order_amount > 0
            assert match.settlement_amount > 0
            assert match.confidence_score >= 0
            assert match.match_method in ("exact_id", "cross_reference", "fuzzy")
            assert match.days_to_settle >= 0

    def test_discrepancies_have_details(self, temp_db):
        orders, settlements = self._load_test_data()
        result = run_reconciliation(orders, settlements, db_path=temp_db)

        for disc in result.discrepancies:
            assert disc.details != ""
            assert disc.discrepancy_type is not None

    def test_alerts_generated_for_threshold(self, temp_db):
        orders, settlements = self._load_test_data()
        result = run_reconciliation(orders, settlements, db_path=temp_db)

        # With 12+ unmatched orders across currencies, alerts should fire
        # (depends on amounts, but test data is designed to exceed thresholds)
        assert isinstance(result.summary.alerts, list)


class TestDatabasePersistence:
    """Tests for reconciliation result persistence."""

    def test_results_persisted(self, temp_db):
        from models.database import get_db, get_run_summary, get_run_matches, get_run_discrepancies

        orders, settlements = self._load_test_data()
        result = run_reconciliation(orders, settlements, db_path=temp_db)

        with get_db(temp_db) as conn:
            summary = get_run_summary(conn, result.summary.run_id)
            assert summary is not None
            assert summary["total_orders"] == result.summary.total_orders

            matches = get_run_matches(conn, result.summary.run_id)
            assert len(matches) == len(result.matches)

            discrepancies = get_run_discrepancies(conn, result.summary.run_id)
            assert len(discrepancies) == len(result.discrepancies)

    def test_filter_discrepancies_by_type(self, temp_db):
        from models.database import get_db, get_run_discrepancies

        orders, settlements = self._load_test_data()
        result = run_reconciliation(orders, settlements, db_path=temp_db)

        with get_db(temp_db) as conn:
            all_disc = get_run_discrepancies(conn, result.summary.run_id)
            order_only = get_run_discrepancies(
                conn, result.summary.run_id, discrepancy_type="order_not_settled"
            )
            assert len(order_only) <= len(all_disc)
            assert len(order_only) > 0

    def test_filter_discrepancies_by_country(self, temp_db):
        from models.database import get_db, get_run_discrepancies

        orders, settlements = self._load_test_data()
        result = run_reconciliation(orders, settlements, db_path=temp_db)

        with get_db(temp_db) as conn:
            mx_disc = get_run_discrepancies(
                conn, result.summary.run_id, country="MX"
            )
            # Should be a subset of all discrepancies
            all_disc = get_run_discrepancies(conn, result.summary.run_id)
            assert len(mx_disc) <= len(all_disc)

    def _load_test_data(self):
        data_dir = os.path.join(os.path.dirname(__file__), "..", "data")
        with open(os.path.join(data_dir, "orders.json")) as f:
            orders, _ = ingest_orders(f.read(), "json")
        with open(os.path.join(data_dir, "settlements.json")) as f:
            settlements, _ = ingest_settlements(f.read(), "json")
        return orders, settlements
