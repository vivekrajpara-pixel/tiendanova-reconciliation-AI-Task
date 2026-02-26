"""Configuration for the TiendaNova Reconciliation Engine."""

import os

# Application
APP_VERSION = "1.0.0"

# Matching tolerances
AMOUNT_TOLERANCE_PERCENT = 2.0  # 2% fuzzy match tolerance
SETTLEMENT_WINDOW_DAYS = 7     # Max days between authorization and settlement

# Confidence scoring
CONFIDENCE_EXACT_ID = 100
CONFIDENCE_ID_AMOUNT_TOLERANCE = 90
CONFIDENCE_FUZZY_MATCH = 75

# Notification thresholds
DISCREPANCY_ALERT_THRESHOLD_USD = 5000.0

# Exchange rates (USD equivalents for threshold calculations)
EXCHANGE_RATES_TO_USD = {
    "USD": 1.0,
    "MXN": 0.058,
    "COP": 0.00024,
    "BRL": 0.19,
}

# Database
DATABASE_PATH = os.environ.get(
    "RECONCILIATION_DB_PATH",
    os.path.join(os.path.dirname(__file__), "reconciliation.db"),
)

# Webhook URL for notifications (optional)
WEBHOOK_URL = os.environ.get("RECONCILIATION_WEBHOOK_URL", "")
