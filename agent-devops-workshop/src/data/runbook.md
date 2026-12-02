# Checkout HTTP 5xx runbook

Last reviewed: 2025-04-18

If checkout HTTP 5xx errors rise with DynamoDB latency:

1. Check OrdersTable request latency.
2. Increase write capacity when latency is above the normal baseline.
3. Recheck checkout errors after five minutes.

This runbook does not include deployment correlation or payment timeout checks.
