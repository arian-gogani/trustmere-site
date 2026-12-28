-- Read-only. SELECT only. Run on a copy or a replica.
-- Prefix wp_ is the WordPress default. Change it if the shop uses another prefix.
-- Pick the query that matches order storage: WooCommerce, Settings, Advanced, Features.

-- 1. High-performance order storage (HPOS).
-- Tables: wp_wc_orders, wp_wc_orders_meta.
-- _transaction_id is stored as wc_orders.transaction_id.
-- _stripe_intent_id and _stripe_charge_captured stay in wc_orders_meta.
SELECT
  o.id AS order_id,
  o.status,
  o.billing_email,
  o.total_amount AS total,
  o.currency,
  o.date_created_gmt AS date_created,
  o.transaction_id,
  MAX(CASE WHEN m.meta_key = '_stripe_intent_id' THEN m.meta_value END) AS stripe_intent_id,
  MAX(CASE WHEN m.meta_key = '_stripe_charge_captured' THEN m.meta_value END) AS stripe_charge_captured,
  o.payment_method
FROM wp_wc_orders AS o
LEFT JOIN wp_wc_orders_meta AS m
  ON m.order_id = o.id
 AND m.meta_key IN ('_stripe_intent_id', '_stripe_charge_captured')
WHERE o.type = 'shop_order'
GROUP BY
  o.id,
  o.status,
  o.billing_email,
  o.total_amount,
  o.currency,
  o.date_created_gmt,
  o.transaction_id,
  o.payment_method
ORDER BY o.id;

-- 2. WordPress posts storage (the old tables).
-- Tables: wp_posts, wp_postmeta.
SELECT
  p.ID AS order_id,
  p.post_status AS status,
  MAX(CASE WHEN m.meta_key = '_billing_email' THEN m.meta_value END) AS billing_email,
  MAX(CASE WHEN m.meta_key = '_order_total' THEN m.meta_value END) AS total,
  MAX(CASE WHEN m.meta_key = '_order_currency' THEN m.meta_value END) AS currency,
  p.post_date_gmt AS date_created,
  MAX(CASE WHEN m.meta_key = '_transaction_id' THEN m.meta_value END) AS transaction_id,
  MAX(CASE WHEN m.meta_key = '_stripe_intent_id' THEN m.meta_value END) AS stripe_intent_id,
  MAX(CASE WHEN m.meta_key = '_stripe_charge_captured' THEN m.meta_value END) AS stripe_charge_captured,
  MAX(CASE WHEN m.meta_key = '_payment_method' THEN m.meta_value END) AS payment_method
FROM wp_posts AS p
LEFT JOIN wp_postmeta AS m
  ON m.post_id = p.ID
WHERE p.post_type = 'shop_order'
GROUP BY p.ID, p.post_status, p.post_date_gmt
ORDER BY p.ID;
