"""Tests for the FastAPI REST API endpoints."""

import io
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


class TestHealthEndpoint:
    """Tests for the health check endpoint."""

    def test_health_check(self, test_client):
        response = test_client.get("/api/v1/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["version"] == "1.0.0"


class TestIngestionEndpoints:
    """Tests for data ingestion endpoints."""

    def test_ingest_orders_json_file(self, test_client):
        data_path = os.path.join(os.path.dirname(__file__), "..", "data", "orders.json")
        with open(data_path, "rb") as f:
            response = test_client.post(
                "/api/v1/ingest/orders?format=json",
                files={"file": ("orders.json", f, "application/json")},
            )
        assert response.status_code == 200
        data = response.json()
        assert data["source"] == "orders"
        assert data["records_ingested"] >= 150

    def test_ingest_settlements_json_file(self, test_client):
        data_path = os.path.join(os.path.dirname(__file__), "..", "data", "settlements.json")
        with open(data_path, "rb") as f:
            response = test_client.post(
                "/api/v1/ingest/settlements?format=json",
                files={"file": ("settlements.json", f, "application/json")},
            )
        assert response.status_code == 200
        data = response.json()
        assert data["source"] == "settlements"
        assert data["records_ingested"] >= 140

    def test_ingest_orders_csv_file(self, test_client):
        data_path = os.path.join(os.path.dirname(__file__), "..", "data", "orders.csv")
        with open(data_path, "rb") as f:
            response = test_client.post(
                "/api/v1/ingest/orders?format=csv",
                files={"file": ("orders.csv", f, "text/csv")},
            )
        assert response.status_code == 200
        data = response.json()
        assert data["records_ingested"] >= 150

    def test_ingest_settlements_csv_file(self, test_client):
        data_path = os.path.join(os.path.dirname(__file__), "..", "data", "settlements.csv")
        with open(data_path, "rb") as f:
            response = test_client.post(
                "/api/v1/ingest/settlements?format=csv",
                files={"file": ("settlements.csv", f, "text/csv")},
            )
        assert response.status_code == 200
        data = response.json()
        assert data["records_ingested"] >= 140

    def test_ingest_orders_json_body(self, test_client):
        records = [
            {
                "order_id": "ORD-API-1",
                "transaction_id": "TXN-API-1",
                "order_amount": 500.0,
                "currency": "MXN",
                "authorization_date": "2025-01-10",
                "payment_method": "CREDIT_CARD",
                "country": "MX",
            }
        ]
        response = test_client.post("/api/v1/ingest/orders/json", json=records)
        assert response.status_code == 200
        assert response.json()["records_ingested"] == 1

    def test_ingest_settlements_json_body(self, test_client):
        records = [
            {
                "provider_transaction_id": "TXN-API-1",
                "settlement_amount": 490.0,
                "settlement_date": "2025-01-12",
                "currency": "MXN",
                "fees_deducted": 10.0,
                "provider_name": "Stripe",
                "country": "MX",
            }
        ]
        response = test_client.post("/api/v1/ingest/settlements/json", json=records)
        assert response.status_code == 200
        assert response.json()["records_ingested"] == 1

    def test_ingestion_status(self, test_client):
        response = test_client.get("/api/v1/ingest/status")
        assert response.status_code == 200
        data = response.json()
        assert "orders_loaded" in data
        assert "settlements_loaded" in data

    def test_clear_ingested_data(self, test_client):
        # First ingest some data
        records = [
            {
                "order_id": "ORD-CLR",
                "transaction_id": "TXN-CLR",
                "order_amount": 100.0,
                "currency": "MXN",
                "authorization_date": "2025-01-10",
                "payment_method": "CREDIT_CARD",
                "country": "MX",
            }
        ]
        test_client.post("/api/v1/ingest/orders/json", json=records)

        response = test_client.delete("/api/v1/ingest/clear")
        assert response.status_code == 200

        status = test_client.get("/api/v1/ingest/status").json()
        assert status["orders_loaded"] == 0


class TestReconciliationEndpoints:
    """Tests for reconciliation run and query endpoints."""

    def _ingest_test_data(self, client):
        """Helper to ingest test data via API."""
        data_dir = os.path.join(os.path.dirname(__file__), "..", "data")

        with open(os.path.join(data_dir, "orders.json"), "rb") as f:
            client.post(
                "/api/v1/ingest/orders?format=json",
                files={"file": ("orders.json", f, "application/json")},
            )
        with open(os.path.join(data_dir, "settlements.json"), "rb") as f:
            client.post(
                "/api/v1/ingest/settlements?format=json",
                files={"file": ("settlements.json", f, "application/json")},
            )

    def test_run_reconciliation(self, test_client):
        self._ingest_test_data(test_client)

        response = test_client.post("/api/v1/reconciliation/run")
        assert response.status_code == 200

        data = response.json()
        assert "summary" in data
        assert "matches" in data
        assert "discrepancies" in data

    def test_reconciliation_summary_fields(self, test_client):
        self._ingest_test_data(test_client)

        response = test_client.post("/api/v1/reconciliation/run")
        summary = response.json()["summary"]

        assert "run_id" in summary
        assert "total_orders" in summary
        assert "total_settlements" in summary
        assert "matched_transactions" in summary
        assert "match_rate_percent" in summary
        assert "total_discrepancies" in summary
        assert "discrepancy_breakdown" in summary
        assert "total_order_amount" in summary
        assert "total_settlement_amount" in summary
        assert "total_fees" in summary

    def test_reconciliation_match_rate(self, test_client):
        self._ingest_test_data(test_client)

        response = test_client.post("/api/v1/reconciliation/run")
        summary = response.json()["summary"]

        assert summary["match_rate_percent"] >= 85.0

    def test_reconciliation_detects_all_discrepancy_types(self, test_client):
        self._ingest_test_data(test_client)

        response = test_client.post("/api/v1/reconciliation/run")
        breakdown = response.json()["summary"]["discrepancy_breakdown"]

        assert breakdown.get("order_not_settled", 0) >= 10
        assert breakdown.get("settlement_not_found", 0) >= 5
        assert breakdown.get("amount_mismatch", 0) >= 3
        assert breakdown.get("duplicate_settlement", 0) >= 2

    def test_reconciliation_with_date_range(self, test_client):
        self._ingest_test_data(test_client)

        response = test_client.post(
            "/api/v1/reconciliation/run?date_start=2025-01-10&date_end=2025-01-15"
        )
        assert response.status_code == 200
        summary = response.json()["summary"]
        assert summary["total_orders"] > 0

    def test_run_without_data_returns_error(self, test_client):
        response = test_client.post("/api/v1/reconciliation/run")
        assert response.status_code == 400

    def test_list_runs(self, test_client):
        self._ingest_test_data(test_client)
        test_client.post("/api/v1/reconciliation/run")

        response = test_client.get("/api/v1/reconciliation/runs")
        assert response.status_code == 200
        assert len(response.json()["runs"]) >= 1

    def test_get_run_summary(self, test_client):
        self._ingest_test_data(test_client)
        run_response = test_client.post("/api/v1/reconciliation/run")
        run_id = run_response.json()["summary"]["run_id"]

        response = test_client.get(f"/api/v1/reconciliation/runs/{run_id}/summary")
        assert response.status_code == 200
        assert response.json()["run_id"] == run_id

    def test_get_run_matches(self, test_client):
        self._ingest_test_data(test_client)
        run_response = test_client.post("/api/v1/reconciliation/run")
        run_id = run_response.json()["summary"]["run_id"]

        response = test_client.get(f"/api/v1/reconciliation/runs/{run_id}/matches")
        assert response.status_code == 200
        assert response.json()["total"] > 0

    def test_get_run_discrepancies(self, test_client):
        self._ingest_test_data(test_client)
        run_response = test_client.post("/api/v1/reconciliation/run")
        run_id = run_response.json()["summary"]["run_id"]

        response = test_client.get(
            f"/api/v1/reconciliation/runs/{run_id}/discrepancies"
        )
        assert response.status_code == 200
        assert response.json()["total"] > 0

    def test_filter_discrepancies_by_type(self, test_client):
        self._ingest_test_data(test_client)
        run_response = test_client.post("/api/v1/reconciliation/run")
        run_id = run_response.json()["summary"]["run_id"]

        response = test_client.get(
            f"/api/v1/reconciliation/runs/{run_id}/discrepancies"
            "?discrepancy_type=order_not_settled"
        )
        assert response.status_code == 200
        data = response.json()
        assert data["filters_applied"]["discrepancy_type"] == "order_not_settled"
        for d in data["discrepancies"]:
            assert d["discrepancy_type"] == "order_not_settled"

    def test_filter_discrepancies_by_country(self, test_client):
        self._ingest_test_data(test_client)
        run_response = test_client.post("/api/v1/reconciliation/run")
        run_id = run_response.json()["summary"]["run_id"]

        response = test_client.get(
            f"/api/v1/reconciliation/runs/{run_id}/discrepancies?country=MX"
        )
        assert response.status_code == 200
        data = response.json()
        assert data["filters_applied"]["country"] == "MX"

    def test_get_unmatched_transactions(self, test_client):
        self._ingest_test_data(test_client)
        run_response = test_client.post("/api/v1/reconciliation/run")
        run_id = run_response.json()["summary"]["run_id"]

        response = test_client.get(
            f"/api/v1/reconciliation/runs/{run_id}/unmatched"
        )
        assert response.status_code == 200
        data = response.json()
        assert "orders_not_settled" in data
        assert "settlements_not_found" in data
        assert data["orders_not_settled"]["total"] >= 10
        assert data["settlements_not_found"]["total"] >= 5

    def test_nonexistent_run_returns_404(self, test_client):
        response = test_client.get(
            "/api/v1/reconciliation/runs/nonexistent/summary"
        )
        assert response.status_code == 404

    def test_matches_pagination(self, test_client):
        self._ingest_test_data(test_client)
        run_response = test_client.post("/api/v1/reconciliation/run")
        run_id = run_response.json()["summary"]["run_id"]

        # Get first page
        response = test_client.get(
            f"/api/v1/reconciliation/runs/{run_id}/matches?limit=10&offset=0"
        )
        assert response.status_code == 200
        data = response.json()
        assert len(data["matches"]) == 10
        assert data["total"] > 10
        assert data["offset"] == 0
        assert data["limit"] == 10

        # Get second page
        response2 = test_client.get(
            f"/api/v1/reconciliation/runs/{run_id}/matches?limit=10&offset=10"
        )
        data2 = response2.json()
        assert len(data2["matches"]) == 10
        assert data2["offset"] == 10

    def test_matches_filter_by_country(self, test_client):
        self._ingest_test_data(test_client)
        run_response = test_client.post("/api/v1/reconciliation/run")
        run_id = run_response.json()["summary"]["run_id"]

        response = test_client.get(
            f"/api/v1/reconciliation/runs/{run_id}/matches?country=MX"
        )
        assert response.status_code == 200
        data = response.json()
        for m in data["matches"]:
            assert m["country"] == "MX"

    def test_matches_filter_by_method(self, test_client):
        self._ingest_test_data(test_client)
        run_response = test_client.post("/api/v1/reconciliation/run")
        run_id = run_response.json()["summary"]["run_id"]

        response = test_client.get(
            f"/api/v1/reconciliation/runs/{run_id}/matches?match_method=exact_id"
        )
        assert response.status_code == 200
        data = response.json()
        for m in data["matches"]:
            assert m["match_method"] == "exact_id"

    def test_matches_filter_by_min_confidence(self, test_client):
        self._ingest_test_data(test_client)
        run_response = test_client.post("/api/v1/reconciliation/run")
        run_id = run_response.json()["summary"]["run_id"]

        response = test_client.get(
            f"/api/v1/reconciliation/runs/{run_id}/matches?min_confidence=100"
        )
        assert response.status_code == 200
        data = response.json()
        for m in data["matches"]:
            assert m["confidence_score"] >= 100

    def test_discrepancies_pagination(self, test_client):
        self._ingest_test_data(test_client)
        run_response = test_client.post("/api/v1/reconciliation/run")
        run_id = run_response.json()["summary"]["run_id"]

        response = test_client.get(
            f"/api/v1/reconciliation/runs/{run_id}/discrepancies?limit=5&offset=0"
        )
        assert response.status_code == 200
        data = response.json()
        assert len(data["discrepancies"]) <= 5
        assert data["total"] > 5
