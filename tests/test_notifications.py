"""Tests for the notification service."""

import os
import sys
from datetime import date

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.schemas import Currency, Country, Discrepancy, DiscrepancyType
from services.notifications import (
    _convert_to_usd,
    calculate_daily_discrepancy_usd,
    calculate_total_discrepancy_usd,
    check_thresholds,
)


class TestCurrencyConversion:
    """Tests for USD conversion."""

    def test_usd_passthrough(self):
        assert _convert_to_usd(100.0, Currency.USD) == 100.0

    def test_mxn_conversion(self):
        result = _convert_to_usd(1000.0, Currency.MXN)
        assert result == pytest.approx(58.0, abs=1.0)

    def test_cop_conversion(self):
        result = _convert_to_usd(1000000.0, Currency.COP)
        assert result == pytest.approx(240.0, abs=10.0)

    def test_brl_conversion(self):
        result = _convert_to_usd(1000.0, Currency.BRL)
        assert result == pytest.approx(190.0, abs=10.0)


class TestThresholdChecks:
    """Tests for discrepancy threshold alerting."""

    def test_alert_on_high_total(self):
        # Create discrepancies totaling >$5000 USD
        discrepancies = [
            Discrepancy(
                discrepancy_type=DiscrepancyType.ORDER_NOT_SETTLED,
                expected_amount=100000.0,  # $5,800 USD equivalent
                currency=Currency.MXN,
                country=Country.MX,
                date=date(2025, 1, 10),
                details="test",
            )
        ]
        alerts = check_thresholds(discrepancies)
        assert any("Total discrepancy" in a for a in alerts)

    def test_no_alert_on_low_total(self):
        discrepancies = [
            Discrepancy(
                discrepancy_type=DiscrepancyType.ORDER_NOT_SETTLED,
                expected_amount=100.0,  # ~$5.80 USD
                currency=Currency.MXN,
                country=Country.MX,
                date=date(2025, 1, 10),
                details="test",
            )
        ]
        alerts = check_thresholds(discrepancies)
        total_alerts = [a for a in alerts if "Total discrepancy" in a]
        assert len(total_alerts) == 0

    def test_alert_on_duplicate_settlements(self):
        discrepancies = [
            Discrepancy(
                discrepancy_type=DiscrepancyType.DUPLICATE_SETTLEMENT,
                expected_amount=500.0,
                currency=Currency.MXN,
                date=date(2025, 1, 10),
                details="test",
            )
        ]
        alerts = check_thresholds(discrepancies)
        assert any("duplicate" in a.lower() for a in alerts)

    def test_daily_threshold_alert(self):
        discrepancies = [
            Discrepancy(
                discrepancy_type=DiscrepancyType.ORDER_NOT_SETTLED,
                expected_amount=200000.0,  # ~$11,600 USD
                currency=Currency.MXN,
                country=Country.MX,
                date=date(2025, 1, 10),
                details="test",
            )
        ]
        alerts = check_thresholds(discrepancies)
        assert any("Daily discrepancy" in a for a in alerts)


class TestDailyCalculation:
    """Tests for daily discrepancy calculation."""

    def test_group_by_day(self):
        discrepancies = [
            Discrepancy(
                discrepancy_type=DiscrepancyType.ORDER_NOT_SETTLED,
                expected_amount=1000.0,
                currency=Currency.USD,
                date=date(2025, 1, 10),
                details="test",
            ),
            Discrepancy(
                discrepancy_type=DiscrepancyType.ORDER_NOT_SETTLED,
                expected_amount=2000.0,
                currency=Currency.USD,
                date=date(2025, 1, 10),
                details="test",
            ),
            Discrepancy(
                discrepancy_type=DiscrepancyType.ORDER_NOT_SETTLED,
                expected_amount=500.0,
                currency=Currency.USD,
                date=date(2025, 1, 11),
                details="test",
            ),
        ]
        daily = calculate_daily_discrepancy_usd(discrepancies)
        assert daily["2025-01-10"] == pytest.approx(3000.0)
        assert daily["2025-01-11"] == pytest.approx(500.0)
