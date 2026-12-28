# Sources, pinned 28 December 2026

Read from public plugin, Shopware and Mollie pages. The plugin was not run. Shopware was not started. No shop database was opened.

## Issue 1421 and the version that fixed it

- Issue: https://github.com/mollie/Shopware6/issues/1421 opened 28 July 2026 by nussjustin-hmmh. Refund made again when an admin opened an order with a return, seen in plugin 4.25.1. Reporter also reproduced it on 5.3.0. Closed 10 August 2026.
- Fix pull request: https://github.com/mollie/Shopware6/pull/1427 "PISHPS-609: Fix double refunds", merged 10 August 2026, merge commit `d3a348902dfeda8936559b82ecc156a1b069006f`.
- First release with the fix: 5.4.0, published 17 August 2026, tag commit `a52e0c7f64a688ef2f6e615c574070cf9c8f8240`. Changelog at that tag, line 13: "Fixed: Opening an order in the administration no longer triggers a duplicate refund for existing returns." https://github.com/mollie/Shopware6/blob/a52e0c7f64a688ef2f6e615c574070cf9c8f8240/CHANGELOG_en-GB.md
- Same line on the 5.12.0 tree, changelog line 108. German changelog at 5.12.0, line 108: "Das Öffnen einer Bestellung in der Administration löst für vorhandene Retouren keine doppelte Erstattung mehr aus." https://github.com/mollie/Shopware6/blob/12eff978f0493e66502dea3d997c7855874b8e1e/CHANGELOG_en-GB.md
- Last 5.x version without the live-version check: 5.3.0, tag commit `ed918ea647b7e3126805a4e0c90c8f067c436c58`. `shopware/Component/Refund/OrderReturnSubscriber.php` lines 30 to 43 call the refund handler on every `order_return` insert, with no version check. https://github.com/mollie/Shopware6/blob/ed918ea647b7e3126805a4e0c90c8f067c436c58/shopware/Component/Refund/OrderReturnSubscriber.php#L30-L43
- Same file at 5.4.0, lines 36 to 40: skip when the context is not the live version. Comment lines 36 to 37 name issue #1421. Lines 79 to 82: `Defaults::LIVE_VERSION`. https://github.com/mollie/Shopware6/blob/a52e0c7f64a688ef2f6e615c574070cf9c8f8240/shopware/Component/Refund/OrderReturnSubscriber.php#L36-L82

## Duplicate payment refund text, still used after 5.4.0

- Changelog 5.3.0 on the 5.12.0 tree, line 118: older duplicate Mollie payments are automatically cancelled or refunded. Line 121: transaction custom fields also expose `order_id`, `payment_id` and `third_party_payment_id`.
- `DuplicatePaymentReconciler.php` at 5.11.0, line 169: `Automatic refund of superseded duplicate payment for order %s`. Lines 160 to 171 call the Mollie refund API only. They do not write `mollie_refund`. https://github.com/mollie/Shopware6/blob/d3191056b929cfa8e8470e674ac87842c0acce70/shopware/Component/Payment/DuplicatePaymentReconciler.php#L160-L171
- `RefundGateway.php` at 5.11.0, lines 83 to 108: `createPaymentRefund` posts to Mollie and returns the Mollie body. No shop table write. https://github.com/mollie/Shopware6/blob/d3191056b929cfa8e8470e674ac87842c0acce70/shopware/Component/Mollie/Gateway/RefundGateway.php#L83-L108
- Changelog 5.12.0 line 8: paid payments are no longer refunded as duplicates after a payment method switch. That is a later bug than 1421.

## How a real shop stores payments, ids and refunds

Plugin 5.12.0, tag commit `12eff978f0493e66502dea3d997c7855874b8e1e`.

- `shopware/Mollie.php` line 8: `EXTENSION = 'mollie_payments'`. https://github.com/mollie/Shopware6/blob/12eff978f0493e66502dea3d997c7855874b8e1e/shopware/Mollie.php#L8
- `shopware/Component/Transaction/TransactionService.php` lines 192 to 210: writes `payment_id` from the Mollie payment id, and stores the same array on the order and on the transaction under `mollie_payments`. https://github.com/mollie/Shopware6/blob/12eff978f0493e66502dea3d997c7855874b8e1e/shopware/Component/Transaction/TransactionService.php#L192-L210
- `shopware/Subscriber/OrderTransactionSubscriber.php` lines 38 to 48: reads the transaction custom fields and takes the Mollie payment id from key `id`. https://github.com/mollie/Shopware6/blob/12eff978f0493e66502dea3d997c7855874b8e1e/shopware/Subscriber/OrderTransactionSubscriber.php#L38-L48
- `src/Migration/Migration1773992876FixOrderIdPaymentIdSwap.php` lines 22 to 46: some shops stored a `tr_` id in `custom_fields.mollie_payments.order_id` instead of `payment_id`. The SQL falls back to that key. https://github.com/mollie/Shopware6/blob/12eff978f0493e66502dea3d997c7855874b8e1e/src/Migration/Migration1773992876FixOrderIdPaymentIdSwap.php#L22-L46

Return refunds are stored. Automatic duplicate-payment refunds are not.

- `CreateRefundRoute.php` lines 117 to 129: a return refund goes through the refund route, then `RefundPersister`. Line 118 stores `swagReturnId` only in Mollie metadata, not in `mollie_refund`. https://github.com/mollie/Shopware6/blob/12eff978f0493e66502dea3d997c7855874b8e1e/shopware/Component/Refund/Route/CreateRefundRoute.php#L117-L129
- `RefundPersister.php` lines 61 to 86: writes `orderId`, `orderVersionId`, `mollieRefundId`, `type`, `publicDescription`, `internalDescription` into `mollie_refund`. https://github.com/mollie/Shopware6/blob/12eff978f0493e66502dea3d997c7855874b8e1e/shopware/Component/Refund/RefundPersister.php#L61-L86
- `RefundDefinition.php` line 23: entity `mollie_refund`. Lines 43 to 51: `id`, `order_id`, `order_version_id`, `mollie_refund_id`, `type`, `public_description`, `internal_description`. No return id column. https://github.com/mollie/Shopware6/blob/12eff978f0493e66502dea3d997c7855874b8e1e/shopware/Component/Refund/DAL/Refund/RefundDefinition.php#L23-L51
- `Migration1669796049CreateRefund.php` lines 23 to 31: `mollie_refund.id` `BINARY(16)`, `order_id` `BINARY(16)`, `mollie_refund_id`, descriptions. https://github.com/mollie/Shopware6/blob/12eff978f0493e66502dea3d997c7855874b8e1e/src/Migration/Migration1669796049CreateRefund.php#L23-L31
- `Migration1678106061OrderVersion.php` lines 31 to 44: `order_version_id` `BINARY(16)` on `mollie_refund`. Line 41 fills live version `Defaults::LIVE_VERSION`. https://github.com/mollie/Shopware6/blob/12eff978f0493e66502dea3d997c7855874b8e1e/src/Migration/Migration1678106061OrderVersion.php#L31-L44
- `Migration1695822535RefundMoveType.php` lines 23 to 29: column `type` on `mollie_refund`.
- `Migration1672671475RefundItem.php` lines 19 to 28: table `mollie_refund_item`, `refund_id` binary(16), `amount` DOUBLE. The return query counts refund rows, not item amounts.
- `OrderReturnLoader.php` line 33: repository `order_return.repository`. Line 9: `Shopware\Commercial\ReturnManagement\Entity\OrderReturn\OrderReturnEntity`. https://github.com/mollie/Shopware6/blob/12eff978f0493e66502dea3d997c7855874b8e1e/shopware/Component/Refund/Return/OrderReturnLoader.php#L9-L33

## Shopware tables, binary ids, live version

- Shopware 6.6.10.7 `OrderTransactionDefinition.php` line 30: entity `order_transaction`. Lines 60 to 70: `id`, `version_id`, `order_id`, order version, `custom_fields`. https://github.com/shopware/shopware/blob/v6.6.10.7/src/Core/Checkout/Order/Aggregate/OrderTransaction/OrderTransactionDefinition.php#L30-L70
- Same tag `OrderDefinition.php` line 56: entity `order`. Line 82: `version_id`. Line 86: `order_number`. Line 115: custom fields. https://github.com/shopware/shopware/blob/v6.6.10.7/src/Core/Checkout/Order/OrderDefinition.php#L56-L115
- `VersionField.php` line 16: storage name `version_id`. https://github.com/shopware/shopware/blob/v6.6.10.7/src/Core/Framework/DataAbstractionLayer/Field/VersionField.php#L16
- `ReferenceVersionField.php` line 43: default storage name `order_version_id` for the order parent. https://github.com/shopware/shopware/blob/v6.6.10.7/src/Core/Framework/DataAbstractionLayer/Field/ReferenceVersionField.php#L43
- `CustomFields.php` line 13: storage name `custom_fields`. https://github.com/shopware/shopware/blob/v6.6.10.7/src/Core/Framework/DataAbstractionLayer/Field/CustomFields.php#L13
- `Defaults.php` line 20: `LIVE_VERSION = '0fa91ce3e96a4bc2be4bd9ce752c3425'`. https://github.com/shopware/shopware/blob/v6.6.10.7/src/Core/Defaults.php#L20
- SWDB Shopware 6.6.10.27 `order_transaction`: `id`, `version_id`, `order_id`, `order_version_id` binary(16), `custom_fields` json. https://swdb.dev/version/6_6_10_27/order_transaction/
- Table `order_return`: named in public Shopware issue 9924. Admin API Order Return lists `id`, `versionId`, `orderId`, `orderVersionId`. Commercial source for that definition is not in a public Shopware core file. https://github.com/shopware/shopware/issues/9924 and https://shopware.stoplight.io/docs/admin-api/643adc6674df1-partially-update-information-about-a-order-return-resource

## Mollie CSV with the refund description

- Balance Report docs: CSV export includes refunds. Example headers include `Date`, `Omschrijving`, `Uitbetalingsbedrag`. Refund rows use transaction type `refund` and id `re_xxxxxxxx`. Docs say CSV headers are Dutch for NL and English for other markets. The published example still shows the Dutch names. https://docs.mollie.com/docs/balance-report
- Settlement Report docs: example headers include `Date`, `Amount`, `ID`, `Description`. Refund rows show the refund description, or the automated description. https://docs.mollie.com/docs/settlement-report
- Help: Reports > Balance report > Export, or Reports > Settlements, or Sales > Export. PayPal refunds are not in those files. Sales export column names are not listed. https://help.mollie.com/hc/en-us/articles/115000667809-How-do-I-export-my-balance-report-transactions-and-settlements
- Because English Balance Report headers are not printed in the docs, `check.py` also accepts named columns: `--description-column`, `--amount-column`, `--date-column`, `--id-column`.

## What this folder does not claim

The plugin was not run. Tests use invented rows only. How many shops hit 1421 or the later duplicate-payment refund is unknown. A listed row is a candidate. A customer who paid twice was rightly refunded.
