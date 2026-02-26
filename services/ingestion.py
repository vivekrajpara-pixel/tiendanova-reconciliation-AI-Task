"""Data ingestion and normalization service.

Handles parsing CSV/JSON files from TiendaNova's order system and payment
provider settlement reports, normalizing them into a common internal format.
"""

import csv
import io
import json
from datetime import date, datetime
from typing import Union

from models.schemas import (
    Country,
    Currency,
    NormalizedOrder,
    NormalizedSettlement,
    OrderTransaction,
    PaymentMethod,
    SettlementRecord,
)


# --- Currency-to-Country Mapping ---
CURRENCY_COUNTRY_MAP = {
    Currency.MXN: Country.MX,
    Currency.COP: Country.CO,
    Currency.BRL: Country.BR,
}


def _parse_date(value: Union[str, date]) -> date:
    """Parse a date from string or return as-is if already a date."""
    if isinstance(value, date):
        return value
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Cannot parse date: {value}")


def _normalize_currency(value: str) -> Currency:
    """Normalize currency string to Currency enum."""
    return Currency(value.upper().strip())


def _normalize_payment_method(value: str) -> PaymentMethod:
    """Normalize payment method string to PaymentMethod enum."""
    mapping = {
        "credit_card": PaymentMethod.CREDIT_CARD,
        "creditcard": PaymentMethod.CREDIT_CARD,
        "credit card": PaymentMethod.CREDIT_CARD,
        "debit_card": PaymentMethod.DEBIT_CARD,
        "debitcard": PaymentMethod.DEBIT_CARD,
        "debit card": PaymentMethod.DEBIT_CARD,
        "oxxo": PaymentMethod.OXXO,
        "boleto": PaymentMethod.BOLETO,
        "pse": PaymentMethod.PSE,
        "bank_transfer": PaymentMethod.BANK_TRANSFER,
        "banktransfer": PaymentMethod.BANK_TRANSFER,
        "bank transfer": PaymentMethod.BANK_TRANSFER,
    }
    normalized = value.lower().strip()
    if normalized in mapping:
        return mapping[normalized]
    return PaymentMethod(value.upper().strip())


def _normalize_country(value: str) -> Country:
    """Normalize country string to Country enum."""
    mapping = {
        "mx": Country.MX,
        "mexico": Country.MX,
        "méxico": Country.MX,
        "co": Country.CO,
        "colombia": Country.CO,
        "br": Country.BR,
        "brazil": Country.BR,
        "brasil": Country.BR,
    }
    normalized = value.lower().strip()
    if normalized in mapping:
        return mapping[normalized]
    return Country(value.upper().strip())


# --- Order Ingestion ---


def parse_orders_json(data: Union[str, list[dict]]) -> tuple[list[OrderTransaction], list[str]]:
    """Parse order transactions from JSON."""
    if isinstance(data, str):
        records = json.loads(data)
    else:
        records = data

    orders = []
    errors = []

    for i, record in enumerate(records):
        try:
            order = OrderTransaction(
                order_id=str(record["order_id"]),
                transaction_id=str(record["transaction_id"]),
                order_amount=float(record["order_amount"]),
                currency=_normalize_currency(record["currency"]),
                authorization_date=_parse_date(record["authorization_date"]),
                payment_method=_normalize_payment_method(record["payment_method"]),
                country=_normalize_country(record["country"]),
                customer_id=record.get("customer_id"),
                provider_reference=record.get("provider_reference"),
            )
            orders.append(order)
        except Exception as e:
            errors.append(f"Row {i}: {str(e)}")

    return orders, errors


def parse_orders_csv(data: str) -> tuple[list[OrderTransaction], list[str]]:
    """Parse order transactions from CSV string."""
    reader = csv.DictReader(io.StringIO(data))
    records = list(reader)
    return parse_orders_json(records)


def normalize_orders(orders: list[OrderTransaction]) -> list[NormalizedOrder]:
    """Normalize order transactions into common internal format."""
    normalized = []
    for order in orders:
        normalized.append(
            NormalizedOrder(
                order_id=order.order_id.strip(),
                transaction_id=order.transaction_id.strip(),
                amount=order.order_amount,
                currency=order.currency,
                date=order.authorization_date,
                payment_method=order.payment_method,
                country=order.country,
                provider_reference=(
                    order.provider_reference.strip()
                    if order.provider_reference
                    else None
                ),
                customer_id=order.customer_id,
            )
        )
    return normalized


# --- Settlement Ingestion ---


def parse_settlements_json(
    data: Union[str, list[dict]],
) -> tuple[list[SettlementRecord], list[str]]:
    """Parse settlement records from JSON."""
    if isinstance(data, str):
        records = json.loads(data)
    else:
        records = data

    settlements = []
    errors = []

    for i, record in enumerate(records):
        try:
            # Infer country from currency if not provided
            currency = _normalize_currency(record["currency"])
            country = None
            if record.get("country"):
                country = _normalize_country(record["country"])
            elif currency in CURRENCY_COUNTRY_MAP:
                country = CURRENCY_COUNTRY_MAP[currency]

            settlement = SettlementRecord(
                provider_transaction_id=str(record["provider_transaction_id"]),
                settlement_amount=float(record["settlement_amount"]),
                settlement_date=_parse_date(record["settlement_date"]),
                currency=currency,
                fees_deducted=float(record.get("fees_deducted", 0.0)),
                provider_name=str(record["provider_name"]),
                order_reference=record.get("order_reference"),
                country=country,
            )
            settlements.append(settlement)
        except Exception as e:
            errors.append(f"Row {i}: {str(e)}")

    return settlements, errors


def parse_settlements_csv(data: str) -> tuple[list[SettlementRecord], list[str]]:
    """Parse settlement records from CSV string."""
    reader = csv.DictReader(io.StringIO(data))
    records = list(reader)
    return parse_settlements_json(records)


def normalize_settlements(
    settlements: list[SettlementRecord],
) -> list[NormalizedSettlement]:
    """Normalize settlement records into common internal format."""
    normalized = []
    for s in settlements:
        gross_amount = s.settlement_amount + s.fees_deducted
        normalized.append(
            NormalizedSettlement(
                provider_transaction_id=s.provider_transaction_id.strip(),
                gross_amount=gross_amount,
                net_amount=s.settlement_amount,
                fees=s.fees_deducted,
                currency=s.currency,
                date=s.settlement_date,
                provider_name=s.provider_name.strip(),
                order_reference=(
                    s.order_reference.strip() if s.order_reference else None
                ),
                country=s.country,
            )
        )
    return normalized


# --- Unified Ingestion ---


def ingest_orders(
    data: str, format: str = "json"
) -> tuple[list[NormalizedOrder], list[str]]:
    """Ingest and normalize orders from raw data."""
    if format.lower() == "csv":
        orders, errors = parse_orders_csv(data)
    else:
        orders, errors = parse_orders_json(data)
    return normalize_orders(orders), errors


def ingest_settlements(
    data: str, format: str = "json"
) -> tuple[list[NormalizedSettlement], list[str]]:
    """Ingest and normalize settlements from raw data."""
    if format.lower() == "csv":
        settlements, errors = parse_settlements_csv(data)
    else:
        settlements, errors = parse_settlements_json(data)
    return normalize_settlements(settlements), errors
