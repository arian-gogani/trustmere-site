# Sources, pinned 28 December 2026

Read from public GitHub, WordPress, Stripe and WooCommerce pages, and from plugin tag 11.3.0. The plugin was not run. No shop database was opened. Nothing was published.

## Three cases

### A. Two paid orders for one cart

- Public WordPress support topic, still describing October 2026: https://wordpress.org/support/topic/duplicate-stripe-charges-after-http-499-checkout-errors-on-two-woocommerce-sites/
- Quote: "The issue results in customers being charged multiple times for the same intended purchase." Steps 6 to 7: the customer submits checkout again, Stripe processes another successful payment, creating another paid WooCommerce order.
- Same thread, 29 October incident: two separate paid WooCommerce orders, two confirmation emails, both orders had their own successful Stripe charge. Logs: first checkout POST HTTP 499 at 12:10:32, second HTTP 200 at 12:10:34.
- Plugin support Thu P. a11n: checkout AJAX interrupted after Stripe charged and WooCommerce marked the order paid; the shopper retries and a second order and charge appear. Duplicate-charge protection named for 11.2.0.

### B. One order, two captured payments, the shop knows one

- Issue 6353, opened 23 December 2026 by alexmeister23, still open on 28 December 2026: https://github.com/woocommerce/woocommerce-gateway-stripe/issues/6353
- Quote: a buyer told "The Stripe API is temporarily unavailable. Please try again in a few minutes." and paying again is charged twice (2 x 50.00 EUR) for one order. Tests on plugin 11.3.0. After the first try the order said "Payment failed". After paying again: two charges of 50.00 and one order with one ticket.
- Comment by terminalstate, 26 December 2026: reproduced on develop 6198c5ce. After a lost response, paying again at once or after 3 minutes charged twice. Waiting 3 minutes can leave one charge and a failed order if the shopper does nothing.

### C. Payment captured, order failed or pending

- Same issue 6353: after the lost response the order said "Payment failed" while Stripe had taken the money.
- Same crash row: if the shopper does nothing, one charge, no ticket, and nothing in the shop's records.
- terminalstate table: "The shopper does nothing | charged once, order `failed`".
- Issue 6353 points at 11.3.0 code: the PaymentIntent id is stored only after the response (`save_intent_to_order`), and a deferred webhook is skipped when the order has no stored intent id.

## Repair in part, one way still open

- Pull request 5988, merged 22 October 2026, merge commit `5848c42c7b8bbe567ba2959a4cb181864aeace50`. Title: Prevent duplicate charges when a checkout cart is resubmitted or double-submitted. https://github.com/woocommerce/woocommerce-gateway-stripe/pull/5988
- First release with that guard: 11.2.0, published 10 November 2026. Changelog line: "Prevent a second charge when an interrupted checkout is resubmitted or two tabs submit the same cart at once". https://github.com/woocommerce/woocommerce-gateway-stripe/blob/11.3.0/changelog.txt
- Release 11.3.0 published 8 December 2026, tag commit `276d51441f88ddd2e0d46be6f7330dde7e83b31f`. Issue 6353 was filed after that, on 23 December 2026, and names 11.3.0.

## Plugin 11.3.0: metadata on the payment

Tag 11.3.0, commit `276d51441f88ddd2e0d46be6f7330dde7e83b31f`.

- `includes/abstracts/abstract-wc-stripe-payment-gateway.php` lines 3137 to 3149: `get_metadata_from_order` sets `customer_name`, `customer_email`, `site_url`, `payment_type` (`recurring` or `single`) and merges `get_order_metadata`. https://github.com/woocommerce/woocommerce-gateway-stripe/blob/11.3.0/includes/abstracts/abstract-wc-stripe-payment-gateway.php#L3137-L3149
- Same file, lines 3121 to 3127: `order_id` is `$order->get_order_number()`, plus `order_key`, `signature`, `tax_amount`. https://github.com/woocommerce/woocommerce-gateway-stripe/blob/11.3.0/includes/abstracts/abstract-wc-stripe-payment-gateway.php#L3121-L3127
- Same file, lines 543 to 548: older Checkout Session metadata uses translated `customer_email`, `order_id`, `site_url`. Recurring adds `payment_type` `recurring` at lines 551 to 554. https://github.com/woocommerce/woocommerce-gateway-stripe/blob/11.3.0/includes/abstracts/abstract-wc-stripe-payment-gateway.php#L543-L554
- `includes/payment-methods/class-wc-stripe-upe-payment-gateway.php` line 4419: PaymentIntent create uses `get_metadata_from_order`. https://github.com/woocommerce/woocommerce-gateway-stripe/blob/11.3.0/includes/payment-methods/class-wc-stripe-upe-payment-gateway.php#L4419
- Webhook handler `get_order_from_intent`, lines 3468 to 3508: finds the order from metadata `signature` and `order_id`. https://github.com/woocommerce/woocommerce-gateway-stripe/blob/11.3.0/includes/class-wc-stripe-webhook-handler.php#L3468-L3508

## Plugin 11.3.0: Stripe ids on the order

- `includes/class-wc-stripe-order-helper.php` line 67: `META_STRIPE_INTENT_ID = '_stripe_intent_id'`. Lines 1241 to 1256: `add_payment_intent_to_order` writes that meta. https://github.com/woocommerce/woocommerce-gateway-stripe/blob/11.3.0/includes/class-wc-stripe-order-helper.php#L67
- Same file, line 158: `META_STRIPE_CHARGE_CAPTURED = '_stripe_charge_captured'`. Lines 1032 to 1033 write `yes` or `no`. Lines 1018 to 1019 treat `'no'` as authorize only. https://github.com/woocommerce/woocommerce-gateway-stripe/blob/11.3.0/includes/class-wc-stripe-order-helper.php#L158
- `includes/abstracts/abstract-wc-stripe-payment-gateway.php` lines 2048 to 2056: `save_intent_to_order` stores the intent on the order, and skips subscriptions. UPE gateway line 4254 calls it only after a response without error. https://github.com/woocommerce/woocommerce-gateway-stripe/blob/11.3.0/includes/abstracts/abstract-wc-stripe-payment-gateway.php#L2048-L2056
- Same gateway file, lines 743, 762, 771, 794: `$order->set_transaction_id(...)` stores the Stripe charge id. WooCommerce keeps that as `_transaction_id`. https://github.com/woocommerce/woocommerce-gateway-stripe/blob/11.3.0/includes/abstracts/abstract-wc-stripe-payment-gateway.php#L743
- `includes/class-wc-stripe-helper.php` lines 1012 to 1021: HPOS looks up `transaction_id`; posts storage looks up `_transaction_id`. Lines 1104 to 1117: both storages look up `_stripe_intent_id`. https://github.com/woocommerce/woocommerce-gateway-stripe/blob/11.3.0/includes/class-wc-stripe-helper.php#L1012-L1117
- Issue 6353 also names 11.3.0 lines: `class-wc-stripe-api.php` line 223 (`wp_generate_uuid4()` as the PaymentIntent idempotency key), lines 299 to 324 (timeout 70, "temporarily unavailable"), webhook handler lines 77 and 2205 to 2206. Those lines match the 11.3.0 tree read here.

## Order storage field names

- WooCommerce `PostToOrderTableMigrator::get_meta_column_config`: `_billing_email` to `billing_email`, `_order_total` to `total_amount`, `_order_currency` to `currency`, `_transaction_id` to `transaction_id`, `_payment_method` to `payment_method`. Core columns: `ID` to `id`, `post_status` to `status`, `post_date_gmt` to `date_created_gmt`, `post_type` to `type`. https://woocommerce.github.io/code-reference/files/woocommerce-src-database-migrations-customordertable-posttoordertablemigrator.html
- HPOS schema: `wp_wc_orders` columns `id`, `status`, `currency`, `type`, `total_amount`, `billing_email`, `date_created_gmt`, `payment_method`, `transaction_id`. `wp_wc_orders_meta` columns `order_id`, `meta_key`, `meta_value`. Example meta_key on that page is `_stripe_customer_id`. https://developer.woocommerce.com/2022/09/15/high-performance-order-storage-database-schema/

## Stripe export columns, refunds, uncaptured, metadata

Stripe help pages for the Dashboard Payments export do not list the CSV header strings. Those names must be given with an option when they differ.

Proven names:

- Payments export: Dashboard Payments, Export. You can export Successful, Refunded, Uncaptured, or All Payments. Columns can be chosen. https://support.stripe.com/questions/exporting-payment-data
- Metadata: custom metadata columns are included in payment exports. Financial reports put metadata in a Metadata section when All Columns is chosen. https://support.stripe.com/questions/customizing-your-reports and https://docs.stripe.com/reports/metadata
- Balance report CSV columns include `charge_id`, `payment_intent_id`, `customer_email`, `currency`, `gross` (major units, yen for JPY), `created_utc`, `charge_created_utc`, `subscription_id`, `invoice_id`, `reporting_category`, `payment_metadata[key]`. https://docs.stripe.com/reports/report-types/balance
- Charge object and real-time sync `charges` columns: `id`, `amount`, `amount_captured`, `amount_refunded`, `captured`, `created`, `currency`, `payment_intent`, `receipt_email`, `refunded`, `status`, `metadata`. Amounts in the API and sync schema are in the smallest currency unit. https://docs.stripe.com/api/charges/object and https://docs.stripe.com/data/data-pipeline/real-time-sync-to-postgres/schema
- `amount_refunded` can be less than `amount` after a partial refund. `refunded` stays false until the charge is fully refunded. https://docs.stripe.com/api/charges/object
- `captured` is false while a charge created without capturing is still uncaptured. `paid` can be true for an authorization that is not captured. https://docs.stripe.com/api/charges/object
- PaymentIntent status `requires_capture` means confirmed and not captured. https://docs.stripe.com/api/payment_intents/object
- Balance report: if you authorize and capture separately, only captured charges appear under reporting category `charge`. Refunds are category `refund`. https://docs.stripe.com/reports/reporting-categories
- JPY is a zero-decimal currency: 500 JPY is amount 500. https://docs.stripe.com/currencies#zero-decimal
- Balance report `decimal_separator` is a run parameter, so a CSV may use comma or period. https://docs.stripe.com/reports/report-types/balance

The check treats a missing captured column as captured unless status or amount captured says otherwise. Uncaptured rows belong in an All Payments or Uncaptured export, with the captured column present.
