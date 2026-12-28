# Shopware Mollie refund check

Shopware 6 shops with Mollie may have paid money back on paid orders. Issue 1421, a second return refund when an admin opened the order, was fixed in plugin 5.4.0 on 17 August 2026. See `SOURCES.md`. Plugin not run.

Without a database, export Mollie refunds. Balance Report and Settlement Report CSVs hold the refund description. If headers differ, name them with `--description-column` and `--amount-column`. `check.py` lists refunds whose text starts with `Automatic refund of superseded duplicate payment for order`, with order, date, amount and sum. Comma or semicolon files and German amounts such as 49,90 work.

Two MySQL SELECT statements in `queries.sql` find live orders where two transactions share a Mollie payment id, and live returns whose order has more than one stored Mollie refund. Automatic duplicate-payment refunds are not stored in the shop.

Same payment id on two transactions is likely wrong. Two different paid payments are likely right. A CSV alone is not enough data. Pass `--shop` to classify.

```
python3 -I check.py
python3 -I test_check.py
```

Invented ids only. Tests: comma and semicolon, 49,90, right refund, wrong refund, return refunded twice, empty file.

MIT licence. Made by Latebind.
