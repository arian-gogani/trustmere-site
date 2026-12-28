# WooCommerce Stripe charged twice

WooCommerce shops with the official Stripe plugin can charge a card twice after a lost answer. Plugin 11.2.0 closed part of that. Issue 6353 still shows one open way on 11.3.0. See `SOURCES.md`. The plugin was not run.

Export Stripe payments and shop orders. `queries.sql` has a read-only SELECT for HPOS and the old tables. `check.py` lists cases A, B and C. A is "look at this": same email, amount and currency within 30 minutes. B is one order, two captured payments. C is a captured payment whose order failed or is pending. Each case shows both payment ids, amounts, times, refunds, what is still open, and a sum per currency.

Left out: a later wanted buy, a renewal, a refunded second payment, an uncaptured authorisation, another shop on the same Stripe account.

Comma or semicolon files work. Yen has no cents. Name a missing header with an option such as `--id-column`. Cents need `--amount-unit minor`.

```
python3 -I check.py payments.csv orders.csv
python3 -I test_check.py
```

Look at both payments at Stripe before any refund. MIT. Latebind.
