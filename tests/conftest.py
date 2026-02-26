"""Shared fixtures for reconciliation engine tests."""

import os
import tempfile
from datetime import date

import pytest
from fastapi.testclient import TestClient

# Ensure project root is importable
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.database import init_db
from models.schemas import (
    Country,
    Currency,
    NormalizedOrder,
    NormalizedSettlement,
    PaymentMethod,
)


@pytest.fixture
def temp_db():
    """Create a temporary database for testing."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    init_db(path)
    yield path
    os.unlink(path)


@pytest.fixture
def sample_orders() -> list[NormalizedOrder]:
    """Sample normalized orders for testing."""
    return [
        NormalizedOrder(
            order_id="ORD-001",
            transaction_id="TXN-001",
            amount=1000.00,
            currency=Currency.MXN,
            date=date(2025, 1, 10),
            payment_method=PaymentMethod.CREDIT_CARD,
            country=Country.MX,
            provider_reference="PRV-001",
        ),
        NormalizedOrder(
            order_id="ORD-002",
            transaction_id="TXN-002",
            amount=500000.00,
            currency=Currency.COP,
            date=date(2025, 1, 11),
            payment_method=PaymentMethod.PSE,
            country=Country.CO,
        ),
        NormalizedOrder(
            order_id="ORD-003",
            transaction_id="TXN-003",
            amount=250.00,
            currency=Currency.BRL,
            date=date(2025, 1, 12),
            payment_method=PaymentMethod.BOLETO,
            country=Country.BR,
        ),
        NormalizedOrder(
            order_id="ORD-004",
            transaction_id="TXN-004",
            amount=2500.00,
            currency=Currency.MXN,
            date=date(2025, 1, 13),
            payment_method=PaymentMethod.OXXO,
            country=Country.MX,
        ),
        NormalizedOrder(
            order_id="ORD-005",
            transaction_id="TXN-005",
            amount=150.00,
            currency=Currency.BRL,
            date=date(2025, 1, 14),
            payment_method=PaymentMethod.CREDIT_CARD,
            country=Country.BR,
        ),
    ]


@pytest.fixture
def sample_settlements() -> list[NormalizedSettlement]:
    """Sample normalized settlements for testing."""
    return [
        NormalizedSettlement(
            provider_transaction_id="TXN-001",
            gross_amount=1000.00,
            net_amount=980.00,
            fees=20.00,
            currency=Currency.MXN,
            date=date(2025, 1, 12),
            provider_name="Stripe_MX",
            order_reference="ORD-001",
            country=Country.MX,
        ),
        NormalizedSettlement(
            provider_transaction_id="TXN-002",
            gross_amount=500000.00,
            net_amount=490000.00,
            fees=10000.00,
            currency=Currency.COP,
            date=date(2025, 1, 13),
            provider_name="PayU_CO",
            order_reference="ORD-002",
            country=Country.CO,
        ),
        NormalizedSettlement(
            provider_transaction_id="TXN-003",
            gross_amount=250.00,
            net_amount=245.00,
            fees=5.00,
            currency=Currency.BRL,
            date=date(2025, 1, 14),
            provider_name="PagSeguro",
            order_reference="ORD-003",
            country=Country.BR,
        ),
        # Orphan settlement - no matching order
        NormalizedSettlement(
            provider_transaction_id="ORPHAN-001",
            gross_amount=800.00,
            net_amount=784.00,
            fees=16.00,
            currency=Currency.MXN,
            date=date(2025, 1, 15),
            provider_name="Conekta",
            country=Country.MX,
        ),
    ]


@pytest.fixture
def test_client(temp_db):
    """Create a FastAPI test client."""
    os.environ["RECONCILIATION_DB_PATH"] = temp_db

    # Need to reimport to pick up new DB path
    import importlib
    import config
    importlib.reload(config)
    import models.database
    importlib.reload(models.database)
    models.database.init_db(temp_db)

    from main import app
    from api.routes import clear_stores
    clear_stores()

    client = TestClient(app)
    yield client
    clear_stores()


@pytest.fixture
def orders_json_data():
    """Sample orders as JSON string."""
    return """[
        {
            "order_id": "ORD-T001",
            "transaction_id": "TXN-T001",
            "order_amount": 1500.00,
            "currency": "MXN",
            "authorization_date": "2025-01-10",
            "payment_method": "CREDIT_CARD",
            "country": "MX",
            "customer_id": "CUST-001",
            "provider_reference": "PRV-T001"
        },
        {
            "order_id": "ORD-T002",
            "transaction_id": "TXN-T002",
            "order_amount": 300000.00,
            "currency": "COP",
            "authorization_date": "2025-01-11",
            "payment_method": "PSE",
            "country": "CO"
        }
    ]"""


@pytest.fixture
def settlements_json_data():
    """Sample settlements as JSON string."""
    return """[
        {
            "provider_transaction_id": "TXN-T001",
            "settlement_amount": 1470.00,
            "settlement_date": "2025-01-12",
            "currency": "MXN",
            "fees_deducted": 30.00,
            "provider_name": "Stripe_MX",
            "order_reference": "ORD-T001",
            "country": "MX"
        },
        {
            "provider_transaction_id": "TXN-T002",
            "settlement_amount": 294000.00,
            "settlement_date": "2025-01-13",
            "currency": "COP",
            "fees_deducted": 6000.00,
            "provider_name": "PayU_CO",
            "order_reference": "ORD-T002",
            "country": "CO"
        }
    ]"""


@pytest.fixture
def orders_csv_data():
    """Sample orders as CSV string."""
    return """order_id,transaction_id,order_amount,currency,authorization_date,payment_method,country,customer_id,provider_reference
ORD-C001,TXN-C001,2000.00,MXN,2025-01-10,CREDIT_CARD,MX,CUST-C1,PRV-C001
ORD-C002,TXN-C002,180.50,BRL,2025-01-11,BOLETO,BR,CUST-C2,PRV-C002"""


@pytest.fixture
def settlements_csv_data():
    """Sample settlements as CSV string."""
    return """provider_transaction_id,settlement_amount,settlement_date,currency,fees_deducted,provider_name,order_reference,country
TXN-C001,1960.00,2025-01-12,MXN,40.00,Stripe_MX,ORD-C001,MX
TXN-C002,176.89,2025-01-13,BRL,3.61,PagSeguro,ORD-C002,BR"""
