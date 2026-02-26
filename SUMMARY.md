# Solution Summary

## Matching Algorithm Approach

The reconciliation engine uses a **three-pass matching algorithm** that progressively applies looser matching criteria, assigning confidence scores based on match quality:

1. **Pass 1 - Exact ID Match (confidence: 100/90):** Matches order `transaction_id` directly against settlement `provider_transaction_id`. This is the highest-confidence match. If the amounts are within 2% tolerance, confidence is 100; otherwise 90 (the match is real but there's a notable amount variance flagged as a discrepancy).

2. **Pass 2 - Cross-Reference Match (confidence: 90/75):** For unmatched records from Pass 1, attempts two cross-reference strategies: (a) order's `provider_reference` matches settlement's `provider_transaction_id`, or (b) settlement's `order_reference` matches order's `order_id`. This handles cases where providers assign different IDs than TiendaNova's system.

3. **Pass 3 - Fuzzy Match (confidence: 75):** For remaining unmatched records, looks for matches based on same currency + amount within 2% tolerance (comparing against both net and gross amounts to account for fees) + settlement date within 7-day window after authorization. Selects the closest amount match when multiple candidates exist.

After matching, the engine runs four discrepancy detection checks: duplicate settlement detection (counting provider_transaction_id occurrences), amount mismatch flagging (matches where variance exceeds 2%), unmatched order flagging (potential revenue loss), and orphan settlement flagging (potential fraud).

## Assumptions

- **Settlement always follows authorization:** Settlements occur 0-7 days after the authorization date; settlements before authorization are rejected as invalid matches.
- **Currency must match exactly:** Cross-currency matching is not attempted; MXN orders can only match MXN settlements.
- **2% is the fee tolerance:** Normal payment processing fees (1-3%) fall within the 2% tolerance, so fee-reduced settlements still match. Anything beyond 2% is flagged as an amount mismatch.
- **Gross amount matching:** The fuzzy matcher compares order amounts against both net (post-fee) and gross (pre-fee) settlement amounts, since the order amount typically represents the pre-fee total.
- **Duplicate detection is ID-based:** Duplicate settlements are identified by repeated `provider_transaction_id` values in the settlement dataset.
- **Exchange rates are static:** For threshold alerting (USD conversion), static exchange rates are used rather than real-time lookups.

## What I'd Improve With More Time

- **Real-time exchange rate integration** for accurate cross-border settlement validation and USD threshold calculations.
- **Partial matching for split payments** — currently each split-payment transaction matches independently; a more sophisticated system would verify the sum of splits equals the original order total.
- **Machine learning-based fuzzy matching** using features like customer ID, merchant category, and transaction patterns to improve match confidence on ambiguous cases.
- **Streaming ingestion** for real-time settlement file processing as providers send data, rather than batch-only.
- **A web dashboard** for the finance team to visually investigate discrepancies, with drill-down from summary to individual transactions.
- **Retry/idempotency** for reconciliation runs, and a proper job queue for long-running reconciliations on large datasets.
- **PostgreSQL** as the production database instead of SQLite, with proper connection pooling and migrations.
