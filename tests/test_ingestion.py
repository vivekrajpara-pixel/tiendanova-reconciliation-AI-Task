"""Tests for data ingestion and normalization service."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.schemas import Country, Currency, PaymentMethod
from services.ingestion import (
    ingest_orders,
    ingest_settlements,
    normalize_orders,
    normalize_settlements,
    parse_orders_csv,
    parse_orders_json,
    parse_settlements_csv,
    parse_settlements_json,
)


class TestOrderIngestion:
    """Tests for order data ingestion."""

    def test_parse_orders_json_string(self, orders_json_data):
        orders, errors = parse_orders_json(orders_json_data)
        assert len(orders) == 2
        assert len(errors) == 0
        assert orders[0].order_id == "ORD-T001"
        assert orders[0].order_amount == 1500.00
        assert orders[0].currency == Currency.MXN
        assert orders[0].payment_method == PaymentMethod.CREDIT_CARD
        assert orders[0].country == Country.MX

    def test_parse_orders_json_list(self):
        records = [
            {
                "order_id": "ORD-1",
                "transaction_id": "TXN-1",
                "order_amount": 100.0,
                "currency": "BRL",
                "authorization_date": "2025-01-10",
                "payment_method": "BOLETO",
                "country": "BR",
            }
        ]
        orders, errors = parse_orders_json(records)
        assert len(orders) == 1
        assert orders[0].currency == Currency.BRL
        assert orders[0].payment_method == PaymentMethod.BOLETO

    def test_parse_orders_csv(self, orders_csv_data):
        orders, errors = parse_orders_csv(orders_csv_data)
        assert len(orders) == 2
        assert len(errors) == 0
        assert orders[0].order_id == "ORD-C001"
        assert orders[1].currency == Currency.BRL

    def test_parse_orders_with_errors(self):
        records = [
            {"order_id": "OK-1", "transaction_id": "T-1", "order_amount": 100,
             "currency": "MXN", "authorization_date": "2025-01-10",
             "payment_method": "CREDIT_CARD", "country": "MX"},
            {"order_id": "BAD-1"},  # Missing required fields
        ]
        orders, errors = parse_orders_json(records)
        assert len(orders) == 1
        assert len(errors) == 1

    def test_normalize_orders(self):
        from models.schemas import OrderTransaction
        from datetime import date

        raw_orders = [
            OrderTransaction(
                order_id="  ORD-1  ",
                transaction_id="  TXN-1  ",
                order_amount=1000.0,
                currency=Currency.MXN,
                authorization_date=date(2025, 1, 10),
                payment_method=PaymentMethod.CREDIT_CARD,
                country=Country.MX,
                provider_reference="  PRV-1  ",
            )
        ]
        normalized = normalize_orders(raw_orders)
        assert len(normalized) == 1
        assert normalized[0].order_id == "ORD-1"  # Stripped
        assert normalized[0].transaction_id == "TXN-1"  # Stripped
        assert normalized[0].provider_reference == "PRV-1"  # Stripped

    def test_ingest_orders_json_format(self, orders_json_data):
        orders, errors = ingest_orders(orders_json_data, "json")
        assert len(orders) == 2
        assert orders[0].order_id == "ORD-T001"

    def test_ingest_orders_csv_format(self, orders_csv_data):
        orders, errors = ingest_orders(orders_csv_data, "csv")
        assert len(orders) == 2

    def test_payment_method_normalization(self):
        records = [
            {"order_id": "O1", "transaction_id": "T1", "order_amount": 100,
             "currency": "MXN", "authorization_date": "2025-01-10",
             "payment_method": "credit card", "country": "MX"},
            {"order_id": "O2", "transaction_id": "T2", "order_amount": 200,
             "currency": "COP", "authorization_date": "2025-01-10",
             "payment_method": "bank_transfer", "country": "CO"},
        ]
        orders, errors = parse_orders_json(records)
        assert orders[0].payment_method == PaymentMethod.CREDIT_CARD
        assert orders[1].payment_method == PaymentMethod.BANK_TRANSFER

    def test_country_normalization(self):
        records = [
            {"order_id": "O1", "transaction_id": "T1", "order_amount": 100,
             "currency": "MXN", "authorization_date": "2025-01-10",
             "payment_method": "CREDIT_CARD", "country": "mexico"},
            {"order_id": "O2", "transaction_id": "T2", "order_amount": 200,
             "currency": "BRL", "authorization_date": "2025-01-10",
             "payment_method": "BOLETO", "country": "brasil"},
        ]
        orders, errors = parse_orders_json(records)
        assert orders[0].country == Country.MX
        assert orders[1].country == Country.BR

    def test_date_format_variants(self):
        for date_str in ["2025-01-10", "2025/01/10", "10-01-2025", "01/10/2025"]:
            records = [
                {"order_id": "O1", "transaction_id": "T1", "order_amount": 100,
                 "currency": "MXN", "authorization_date": date_str,
                 "payment_method": "CREDIT_CARD", "country": "MX"},
            ]
            orders, errors = parse_orders_json(records)
            assert len(orders) == 1


class TestSettlementIngestion:
    """Tests for settlement data ingestion."""

    def test_parse_settlements_json(self, settlements_json_data):
        settlements, errors = parse_settlements_json(settlements_json_data)
        assert len(settlements) == 2
        assert len(errors) == 0
        assert settlements[0].provider_transaction_id == "TXN-T001"
        assert settlements[0].settlement_amount == 1470.00
        assert settlements[0].fees_deducted == 30.00

    def test_parse_settlements_csv(self, settlements_csv_data):
        settlements, errors = parse_settlements_csv(settlements_csv_data)
        assert len(settlements) == 2
        assert settlements[0].provider_transaction_id == "TXN-C001"

    def test_normalize_settlements(self):
        from models.schemas import SettlementRecord
        from datetime import date

        raw = [
            SettlementRecord(
                provider_transaction_id="  TXN-1  ",
                settlement_amount=980.00,
                settlement_date=date(2025, 1, 12),
                currency=Currency.MXN,
                fees_deducted=20.00,
                provider_name="  Stripe_MX  ",
                order_reference="  ORD-1  ",
                country=Country.MX,
            )
        ]
        normalized = normalize_settlements(raw)
        assert len(normalized) == 1
        assert normalized[0].provider_transaction_id == "TXN-1"
        assert normalized[0].gross_amount == 1000.00  # net + fees
        assert normalized[0].net_amount == 980.00
        assert normalized[0].fees == 20.00
        assert normalized[0].provider_name == "Stripe_MX"

    def test_infer_country_from_currency(self):
        records = [
            {"provider_transaction_id": "T1", "settlement_amount": 100,
             "settlement_date": "2025-01-12", "currency": "MXN",
             "fees_deducted": 2, "provider_name": "Stripe"},
        ]
        settlements, _ = parse_settlements_json(records)
        assert settlements[0].country == Country.MX

    def test_settlement_with_no_fees(self):
        records = [
            {"provider_transaction_id": "T1", "settlement_amount": 100,
             "settlement_date": "2025-01-12", "currency": "BRL",
             "provider_name": "PagSeguro"},
        ]
        settlements, _ = parse_settlements_json(records)
        assert settlements[0].fees_deducted == 0.0

    def test_parse_settlements_with_errors(self):
        records = [
            {"provider_transaction_id": "T1", "settlement_amount": 100,
             "settlement_date": "2025-01-12", "currency": "MXN",
             "provider_name": "Stripe"},
            {"bad_field": "value"},  # Missing required fields
        ]
        settlements, errors = parse_settlements_json(records)
        assert len(settlements) == 1
        assert len(errors) == 1


class TestFullDataIngestion:
    """Tests using the generated test data files."""

    def test_ingest_generated_orders_json(self):
        data_path = os.path.join(os.path.dirname(__file__), "..", "data", "orders.json")
        with open(data_path) as f:
            data = f.read()
        orders, errors = ingest_orders(data, "json")
        assert len(orders) >= 150
        assert len(errors) == 0

    def test_ingest_generated_orders_csv(self):
        data_path = os.path.join(os.path.dirname(__file__), "..", "data", "orders.csv")
        with open(data_path) as f:
            data = f.read()
        orders, errors = ingest_orders(data, "csv")
        assert len(orders) >= 150
        assert len(errors) == 0

    def test_ingest_generated_settlements_json(self):
        data_path = os.path.join(os.path.dirname(__file__), "..", "data", "settlements.json")
        with open(data_path) as f:
            data = f.read()
        settlements, errors = ingest_settlements(data, "json")
        assert len(settlements) >= 140
        assert len(errors) == 0

    def test_ingest_generated_settlements_csv(self):
        data_path = os.path.join(os.path.dirname(__file__), "..", "data", "settlements.csv")
        with open(data_path) as f:
            data = f.read()
        settlements, errors = ingest_settlements(data, "csv")
        assert len(settlements) >= 140
        assert len(errors) == 0

    def test_multi_currency_coverage(self):
        data_path = os.path.join(os.path.dirname(__file__), "..", "data", "orders.json")
        with open(data_path) as f:
            data = f.read()
        orders, _ = ingest_orders(data, "json")
        currencies = {o.currency for o in orders}
        assert Currency.MXN in currencies
        assert Currency.COP in currencies
        assert Currency.BRL in currencies

    def test_multi_country_coverage(self):
        data_path = os.path.join(os.path.dirname(__file__), "..", "data", "orders.json")
        with open(data_path) as f:
            data = f.read()
        orders, _ = ingest_orders(data, "json")
        countries = {o.country for o in orders}
        assert Country.MX in countries
        assert Country.CO in countries
        assert Country.BR in countries
