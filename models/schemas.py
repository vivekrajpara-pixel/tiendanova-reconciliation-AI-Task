"""Pydantic schemas for the reconciliation engine."""

from __future__ import annotations

import datetime as dt
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class Currency(str, Enum):
    MXN = "MXN"
    COP = "COP"
    BRL = "BRL"
    USD = "USD"


class PaymentMethod(str, Enum):
    CREDIT_CARD = "CREDIT_CARD"
    DEBIT_CARD = "DEBIT_CARD"
    OXXO = "OXXO"
    BOLETO = "BOLETO"
    PSE = "PSE"
    BANK_TRANSFER = "BANK_TRANSFER"


class Country(str, Enum):
    MX = "MX"
    CO = "CO"
    BR = "BR"


class DiscrepancyType(str, Enum):
    ORDER_NOT_SETTLED = "order_not_settled"
    SETTLEMENT_NOT_FOUND = "settlement_not_found"
    AMOUNT_MISMATCH = "amount_mismatch"
    DUPLICATE_SETTLEMENT = "duplicate_settlement"


class ReconciliationStatus(str, Enum):
    MATCHED = "matched"
    UNMATCHED = "unmatched"
    DISCREPANCY = "discrepancy"


# --- Input Schemas ---


class OrderTransaction(BaseModel):
    """A transaction record from TiendaNova's order system."""
    order_id: str
    transaction_id: str
    order_amount: float
    currency: Currency
    authorization_date: dt.date
    payment_method: PaymentMethod
    country: Country
    customer_id: Optional[str] = None
    provider_reference: Optional[str] = None


class SettlementRecord(BaseModel):
    """A record from a payment provider's settlement report."""
    provider_transaction_id: str
    settlement_amount: float
    settlement_date: dt.date
    currency: Currency
    fees_deducted: float = 0.0
    provider_name: str
    order_reference: Optional[str] = None
    country: Optional[Country] = None


# --- Internal Normalized Format ---


class NormalizedOrder(BaseModel):
    """Normalized internal representation of an order transaction."""
    order_id: str
    transaction_id: str
    amount: float
    currency: Currency
    date: dt.date
    payment_method: PaymentMethod
    country: Country
    provider_reference: Optional[str] = None
    customer_id: Optional[str] = None


class NormalizedSettlement(BaseModel):
    """Normalized internal representation of a settlement record."""
    provider_transaction_id: str
    gross_amount: float
    net_amount: float
    fees: float
    currency: Currency
    date: dt.date
    provider_name: str
    order_reference: Optional[str] = None
    country: Optional[Country] = None


# --- Matching Results ---


class MatchResult(BaseModel):
    """Result of matching an order to a settlement."""
    order_id: str
    transaction_id: str
    provider_transaction_id: str
    order_amount: float
    settlement_amount: float
    settlement_gross_amount: float
    fees: float
    currency: Currency
    country: Country
    authorization_date: dt.date
    settlement_date: dt.date
    confidence_score: int = Field(ge=0, le=100)
    match_method: str  # "exact_id", "cross_reference", "fuzzy"
    amount_variance_percent: float
    days_to_settle: int


class Discrepancy(BaseModel):
    """A flagged discrepancy found during reconciliation."""
    discrepancy_type: DiscrepancyType
    order_id: Optional[str] = None
    transaction_id: Optional[str] = None
    provider_transaction_id: Optional[str] = None
    expected_amount: Optional[float] = None
    actual_amount: Optional[float] = None
    currency: Optional[Currency] = None
    country: Optional[Country] = None
    date: Optional[dt.date] = None
    details: str = ""
    amount_variance_percent: Optional[float] = None


# --- API Response Schemas ---


class ReconciliationSummary(BaseModel):
    """Summary of a reconciliation run."""
    run_id: str
    run_timestamp: dt.datetime
    date_range_start: dt.date
    date_range_end: dt.date
    total_orders: int
    total_settlements: int
    matched_transactions: int
    match_rate_percent: float
    total_discrepancies: int
    discrepancy_breakdown: dict[str, int]
    total_order_amount: float
    total_settlement_amount: float
    total_fees: float
    unmatched_order_amount: float
    unmatched_settlement_amount: float
    alerts: list[str] = []


class ReconciliationRunResponse(BaseModel):
    """Full response from a reconciliation run."""
    summary: ReconciliationSummary
    matches: list[MatchResult]
    discrepancies: list[Discrepancy]


class DiscrepancyListResponse(BaseModel):
    """Response for discrepancy listing endpoint."""
    total: int
    discrepancies: list[Discrepancy]
    filters_applied: dict[str, str] = {}


class IngestionResponse(BaseModel):
    """Response after data ingestion."""
    source: str
    records_ingested: int
    records_rejected: int
    errors: list[str] = []


class HealthResponse(BaseModel):
    """Health check response."""
    status: str
    version: str
    database_connected: bool
