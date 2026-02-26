"""Notification service for discrepancy alerts.

Sends alerts when discrepancies exceed configured thresholds.
Supports webhook notifications and logging.
"""

import json
import logging
from datetime import date

from config import (
    DISCREPANCY_ALERT_THRESHOLD_USD,
    EXCHANGE_RATES_TO_USD,
    WEBHOOK_URL,
)
from models.schemas import Currency, Discrepancy, DiscrepancyType

logger = logging.getLogger(__name__)


def _convert_to_usd(amount: float, currency: Currency) -> float:
    """Convert an amount to USD using configured exchange rates."""
    rate = EXCHANGE_RATES_TO_USD.get(currency.value, 1.0)
    return amount * rate


def calculate_total_discrepancy_usd(discrepancies: list[Discrepancy]) -> float:
    """Calculate total discrepancy value in USD."""
    total = 0.0
    for d in discrepancies:
        amount = d.expected_amount or d.actual_amount or 0.0
        currency = d.currency or Currency.USD
        total += _convert_to_usd(amount, currency)
    return total


def calculate_daily_discrepancy_usd(
    discrepancies: list[Discrepancy],
) -> dict[str, float]:
    """Calculate discrepancy totals by day in USD."""
    daily: dict[str, float] = {}
    for d in discrepancies:
        if not d.date:
            continue
        day_key = d.date.isoformat()
        amount = d.expected_amount or d.actual_amount or 0.0
        currency = d.currency or Currency.USD
        daily[day_key] = daily.get(day_key, 0.0) + _convert_to_usd(amount, currency)
    return daily


def check_thresholds(discrepancies: list[Discrepancy]) -> list[str]:
    """Check if discrepancy thresholds are exceeded. Returns list of alert messages."""
    alerts: list[str] = []

    total_usd = calculate_total_discrepancy_usd(discrepancies)
    if total_usd > DISCREPANCY_ALERT_THRESHOLD_USD:
        alerts.append(
            f"ALERT: Total discrepancy value ${total_usd:,.2f} USD exceeds "
            f"threshold of ${DISCREPANCY_ALERT_THRESHOLD_USD:,.2f} USD"
        )

    daily = calculate_daily_discrepancy_usd(discrepancies)
    for day, amount in daily.items():
        if amount > DISCREPANCY_ALERT_THRESHOLD_USD:
            alerts.append(
                f"ALERT: Daily discrepancy on {day} is ${amount:,.2f} USD, "
                f"exceeding threshold of ${DISCREPANCY_ALERT_THRESHOLD_USD:,.2f} USD"
            )

    # Count-based alerts
    type_counts: dict[str, int] = {}
    for d in discrepancies:
        type_counts[d.discrepancy_type.value] = (
            type_counts.get(d.discrepancy_type.value, 0) + 1
        )

    dup_count = type_counts.get(DiscrepancyType.DUPLICATE_SETTLEMENT.value, 0)
    if dup_count > 0:
        alerts.append(
            f"ALERT: {dup_count} duplicate settlement(s) detected - "
            f"investigate immediately for potential double-charging"
        )

    return alerts


def send_webhook_notification(alerts: list[str], run_id: str) -> bool:
    """Send alerts via webhook (logs if no webhook URL configured)."""
    if not alerts:
        return True

    payload = {
        "run_id": run_id,
        "alert_count": len(alerts),
        "alerts": alerts,
    }

    if WEBHOOK_URL:
        try:
            import httpx

            response = httpx.post(
                WEBHOOK_URL,
                json=payload,
                timeout=10.0,
            )
            response.raise_for_status()
            logger.info(f"Webhook notification sent for run {run_id}")
            return True
        except Exception as e:
            logger.error(f"Failed to send webhook notification: {e}")
            return False
    else:
        for alert in alerts:
            logger.warning(f"[Run {run_id}] {alert}")
        return True
