-- Read-only MySQL for Shopware 6. SELECT only. Run on a copy or a replica.
-- Live version id is Shopware Defaults::LIVE_VERSION.
-- Automatic duplicate-payment refunds are not stored in the shop. Use the CSV check for those.

-- 1. Orders where two live transactions carry the same Mollie payment id.
SELECT
  o.order_number,
  LOWER(HEX(o.id)) AS order_id,
  COALESCE(
    NULLIF(JSON_UNQUOTE(JSON_EXTRACT(t.custom_fields, '$.mollie_payments.id')), ''),
    NULLIF(JSON_UNQUOTE(JSON_EXTRACT(t.custom_fields, '$.mollie_payments.payment_id')), ''),
    CASE
      WHEN JSON_UNQUOTE(JSON_EXTRACT(t.custom_fields, '$.mollie_payments.order_id')) LIKE 'tr\\_%' ESCAPE '\\'
      THEN JSON_UNQUOTE(JSON_EXTRACT(t.custom_fields, '$.mollie_payments.order_id'))
      ELSE NULL
    END
  ) AS mollie_payment_id,
  COUNT(*) AS transaction_count
FROM `order_transaction` AS t
INNER JOIN `order` AS o
  ON o.id = t.order_id
 AND o.version_id = t.order_version_id
WHERE t.version_id = UNHEX('0fa91ce3e96a4bc2be4bd9ce752c3425')
  AND o.version_id = UNHEX('0fa91ce3e96a4bc2be4bd9ce752c3425')
GROUP BY
  o.id,
  o.version_id,
  o.order_number,
  COALESCE(
    NULLIF(JSON_UNQUOTE(JSON_EXTRACT(t.custom_fields, '$.mollie_payments.id')), ''),
    NULLIF(JSON_UNQUOTE(JSON_EXTRACT(t.custom_fields, '$.mollie_payments.payment_id')), ''),
    CASE
      WHEN JSON_UNQUOTE(JSON_EXTRACT(t.custom_fields, '$.mollie_payments.order_id')) LIKE 'tr\\_%' ESCAPE '\\'
      THEN JSON_UNQUOTE(JSON_EXTRACT(t.custom_fields, '$.mollie_payments.order_id'))
      ELSE NULL
    END
  )
HAVING mollie_payment_id IS NOT NULL
   AND mollie_payment_id <> ''
   AND COUNT(*) >= 2
ORDER BY o.order_number, mollie_payment_id;

-- 2. Live returns whose order has more than one stored Mollie refund.
-- Needs Shopware Commercial Return Management (table order_return).
-- mollie_refund has no return id, so this counts refunds on the order of the return.
SELECT
  o.order_number,
  LOWER(HEX(r.id)) AS return_id,
  COUNT(mr.id) AS refund_count
FROM `order_return` AS r
INNER JOIN `order` AS o
  ON o.id = r.order_id
 AND o.version_id = r.order_version_id
INNER JOIN `mollie_refund` AS mr
  ON mr.order_id = r.order_id
 AND mr.order_version_id = r.order_version_id
WHERE r.version_id = UNHEX('0fa91ce3e96a4bc2be4bd9ce752c3425')
  AND r.order_version_id = UNHEX('0fa91ce3e96a4bc2be4bd9ce752c3425')
GROUP BY o.order_number, r.id
HAVING COUNT(mr.id) > 1
ORDER BY o.order_number, return_id;
