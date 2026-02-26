#!/usr/bin/env python3
"""
Test data generator for TiendaNova Payment Reconciliation Engine.

Generates realistic order transactions and settlement reports with
deliberately planted discrepancies for testing the reconciliation engine.

Planted discrepancies:
- 12 "order not settled" (orders with no matching settlement)
- 7 "settlement not found" (orphan settlements with no matching order)
- 4 "amount mismatch" (matched but amounts differ >2%)
- 3 "duplicate settlement" (same transaction settled multiple times)
"""

import csv
import json
import os
import random
import string
from datetime import date, timedelta

random.seed(42)  # Reproducible test data

# --- Configuration ---
BASE_DATE = date(2025, 1, 10)
DATE_RANGE_DAYS = 10
NUM_ORDERS = 155
OUTPUT_DIR = os.path.dirname(os.path.abspath(__file__))

# Country/currency configs
COUNTRIES = [
    {"code": "MX", "currency": "MXN", "methods": ["CREDIT_CARD", "DEBIT_CARD", "OXXO"], "providers": ["Stripe_MX", "Conekta", "MercadoPago_MX"]},
    {"code": "CO", "currency": "COP", "methods": ["CREDIT_CARD", "PSE", "BANK_TRANSFER"], "providers": ["PayU_CO", "Wompi", "MercadoPago_CO"]},
    {"code": "BR", "currency": "BRL", "methods": ["CREDIT_CARD", "BOLETO", "DEBIT_CARD"], "providers": ["Stripe_BR", "PagSeguro", "MercadoPago_BR"]},
]

# Amount ranges per currency (realistic)
AMOUNT_RANGES = {
    "MXN": (100, 15000),
    "COP": (20000, 2000000),
    "BRL": (30, 3000),
}


def random_id(prefix: str, length: int = 8) -> str:
    chars = string.ascii_uppercase + string.digits
    return f"{prefix}-{''.join(random.choices(chars, k=length))}"


def random_amount(currency: str) -> float:
    low, high = AMOUNT_RANGES[currency]
    return round(random.uniform(low, high), 2)


def random_date_in_range() -> date:
    return BASE_DATE + timedelta(days=random.randint(0, DATE_RANGE_DAYS - 1))


def generate_orders():
    """Generate order transactions."""
    orders = []

    for i in range(NUM_ORDERS):
        country = random.choice(COUNTRIES)
        auth_date = random_date_in_range()
        method = random.choice(country["methods"])
        amount = random_amount(country["currency"])
        order_id = random_id("ORD", 10)
        txn_id = random_id("TXN", 12)
        provider_ref = random_id("PRV", 12)
        customer_id = random_id("CUST", 8)

        order = {
            "order_id": order_id,
            "transaction_id": txn_id,
            "order_amount": amount,
            "currency": country["currency"],
            "authorization_date": auth_date.isoformat(),
            "payment_method": method,
            "country": country["code"],
            "customer_id": customer_id,
            "provider_reference": provider_ref,
        }
        orders.append(order)

    # Add 3 split payment orders (one order_id with multiple transaction_ids)
    for _ in range(3):
        country = random.choice(COUNTRIES)
        auth_date = random_date_in_range()
        order_id = random_id("ORD", 10)
        total_amount = random_amount(country["currency"])
        split1 = round(total_amount * 0.6, 2)
        split2 = round(total_amount - split1, 2)
        customer_id = random_id("CUST", 8)

        for split_amount in [split1, split2]:
            txn_id = random_id("TXN", 12)
            provider_ref = random_id("PRV", 12)
            orders.append({
                "order_id": order_id,
                "transaction_id": txn_id,
                "order_amount": split_amount,
                "currency": country["currency"],
                "authorization_date": auth_date.isoformat(),
                "payment_method": random.choice(country["methods"]),
                "country": country["code"],
                "customer_id": customer_id,
                "provider_reference": provider_ref,
            })

    return orders


def generate_settlements(orders):
    """Generate settlement records based on orders, with planted discrepancies."""
    settlements = []

    # Separate orders into: matched normally, unmatched (order_not_settled), amount_mismatch
    all_orders = list(orders)
    random.shuffle(all_orders)

    # Pick 12 orders that will NOT have settlements (order_not_settled)
    orders_not_settled_indices = set(random.sample(range(len(all_orders)), 12))

    # Pick 4 orders for amount mismatch (>2% difference)
    remaining = [i for i in range(len(all_orders)) if i not in orders_not_settled_indices]
    amount_mismatch_indices = set(random.sample(remaining, 4))

    # Pick 3 orders for duplicate settlements
    remaining2 = [i for i in remaining if i not in amount_mismatch_indices]
    duplicate_indices = set(random.sample(remaining2, 3))

    for i, order in enumerate(all_orders):
        if i in orders_not_settled_indices:
            # Skip - no settlement for this order
            continue

        auth_date = date.fromisoformat(order["authorization_date"])
        settle_lag = random.randint(1, 5)
        settle_date = auth_date + timedelta(days=settle_lag)

        # Normal fee: 1-3%
        fee_rate = random.uniform(0.01, 0.03)
        order_amount = order["order_amount"]
        fees = round(order_amount * fee_rate, 2)

        if i in amount_mismatch_indices:
            # Create amount mismatch: settlement gross amount differs from order
            # by 5-15% (simulates currency conversion error or wrong amount settled).
            # Keep fees normal so gross_amount != order_amount.
            mismatch_rate = random.uniform(0.05, 0.15)
            mismatched_gross = round(order_amount * (1 - mismatch_rate), 2)
            settlement_amount = round(mismatched_gross - fees, 2)
        else:
            settlement_amount = round(order_amount - fees, 2)

        country_config = next(c for c in COUNTRIES if c["code"] == order["country"])
        provider = random.choice(country_config["providers"])

        settlement = {
            "provider_transaction_id": order["transaction_id"],
            "settlement_amount": settlement_amount,
            "settlement_date": settle_date.isoformat(),
            "currency": order["currency"],
            "fees_deducted": fees,
            "provider_name": provider,
            "order_reference": order["order_id"],
            "country": order["country"],
        }
        settlements.append(settlement)

        # Create duplicates for selected orders
        if i in duplicate_indices:
            dup_settle_date = settle_date + timedelta(days=random.randint(1, 3))
            dup = dict(settlement)
            dup["settlement_date"] = dup_settle_date.isoformat()
            settlements.append(dup)

    # Add 7 orphan settlements (settlement_not_found)
    for _ in range(7):
        country = random.choice(COUNTRIES)
        orphan_date = random_date_in_range() + timedelta(days=random.randint(1, 5))
        amount = random_amount(country["currency"])
        fee_rate = random.uniform(0.01, 0.03)
        fees = round(amount * fee_rate, 2)

        settlements.append({
            "provider_transaction_id": random_id("ORPHAN", 12),
            "settlement_amount": round(amount - fees, 2),
            "settlement_date": orphan_date.isoformat(),
            "currency": country["currency"],
            "fees_deducted": fees,
            "provider_name": random.choice(country["providers"]),
            "order_reference": None,
            "country": country["code"],
        })

    random.shuffle(settlements)
    return settlements


def write_json(data, filename):
    filepath = os.path.join(OUTPUT_DIR, filename)
    with open(filepath, "w") as f:
        json.dump(data, f, indent=2)
    print(f"  Written {len(data)} records to {filepath}")


def write_csv(data, filename):
    filepath = os.path.join(OUTPUT_DIR, filename)
    if not data:
        return
    keys = data[0].keys()
    with open(filepath, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=keys)
        writer.writeheader()
        writer.writerows(data)
    print(f"  Written {len(data)} records to {filepath}")


def print_summary(orders, settlements):
    print("\n=== Test Data Summary ===")
    print(f"Total orders: {len(orders)}")
    print(f"Total settlements: {len(settlements)}")

    # Count by country
    for c in COUNTRIES:
        o_count = sum(1 for o in orders if o["country"] == c["code"])
        s_count = sum(1 for s in settlements if s.get("country") == c["code"])
        print(f"  {c['code']} ({c['currency']}): {o_count} orders, {s_count} settlements")

    # Count split payments
    from collections import Counter
    order_id_counts = Counter(o["order_id"] for o in orders)
    splits = sum(1 for count in order_id_counts.values() if count > 1)
    print(f"Split payment orders: {splits}")

    # Count expected discrepancies
    order_txn_ids = {o["transaction_id"] for o in orders}
    settle_txn_ids = [s["provider_transaction_id"] for s in settlements]
    settle_txn_id_set = set(settle_txn_ids)

    orphans = sum(1 for s in settlements if s["provider_transaction_id"].startswith("ORPHAN"))
    unsettled = sum(1 for o in orders if o["transaction_id"] not in settle_txn_id_set)

    dup_counts = Counter(settle_txn_ids)
    duplicates = sum(1 for txn_id, count in dup_counts.items() if count > 1)

    print(f"\nExpected discrepancies:")
    print(f"  Orders not settled: {unsettled}")
    print(f"  Settlements not found (orphans): {orphans}")
    print(f"  Duplicate settlements: {duplicates}")
    print(f"  Amount mismatches: 4 (planted with >5% variance)")


if __name__ == "__main__":
    print("Generating TiendaNova test data...")

    orders = generate_orders()
    settlements = generate_settlements(orders)

    print("\nWriting files:")
    write_json(orders, "orders.json")
    write_csv(orders, "orders.csv")
    write_json(settlements, "settlements.json")
    write_csv(settlements, "settlements.csv")

    print_summary(orders, settlements)
    print("\nDone! Test data generated successfully.")
