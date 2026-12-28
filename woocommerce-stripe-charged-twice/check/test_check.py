#!/usr/bin/env python3
"""Tests on invented rows. python3 -I test_check.py
The plugin was not run.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import check  # noqa: E402


PAY_HEADER = (
    "id,created,amount,amount_refunded,amount_captured,currency,captured,"
    "customer_email,payment_intent,status,metadata"
)
ORDER_HEADER = (
    "order_id,status,billing_email,total,currency,date_created,"
    "transaction_id,stripe_intent_id,stripe_charge_captured,payment_method"
)


def meta(order_id: str, email: str, site: str = "https://shop-one.example", kind: str = "single") -> str:
    blob = (
        '{""order_id"":""%s"",""customer_email"":""%s"",""site_url"":""%s"",""payment_type"":""%s""}'
        % (order_id, email, site, kind)
    )
    return '"%s"' % blob


def pay_row(
    pid: str,
    created: str,
    amount: str,
    email: str,
    order_id: str,
    intent: str,
    refunded: str = "0.00",
    captured_amt: str | None = None,
    currency: str = "EUR",
    captured: str = "true",
    status: str = "succeeded",
    site: str = "https://shop-one.example",
    kind: str = "single",
) -> str:
    cap_amt = captured_amt if captured_amt is not None else amount
    return ",".join(
        [
            pid,
            created,
            amount,
            refunded,
            cap_amt,
            currency,
            captured,
            email,
            intent,
            status,
            meta(order_id, email, site, kind),
        ]
    )


def order_row(
    oid: str,
    status: str,
    email: str,
    total: str,
    created: str,
    txn: str = "",
    intent: str = "",
    captured: str = "yes",
    currency: str = "EUR",
) -> str:
    return ",".join(
        [oid, status, email, total, currency, created, txn, intent, captured, "stripe"]
    )


class CheckTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def path(self, name: str) -> str:
        return os.path.join(self.tmp.name, name)

    def write(self, name: str, text: str) -> str:
        path = self.path(name)
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        return path

    def run_check(self, payments: str, orders: str, extra: list[str] | None = None) -> str:
        parser = check.build_parser()
        argv = [payments, orders] + (extra or [])
        opts = parser.parse_args(argv)
        return check.run(payments, orders, opts)

    def test_sample_matches_output(self) -> None:
        with open(os.path.join(HERE, "output.txt"), encoding="utf-8") as handle:
            expected = handle.read()
        got = subprocess.check_output(
            [sys.executable, "-I", os.path.join(HERE, "check.py")],
            cwd=HERE,
            text=True,
        )
        self.assertEqual(got, expected)

    def test_case_a_two_paid_orders(self) -> None:
        payments = self.write(
            "p.csv",
            PAY_HEADER
            + "\n"
            + pay_row("ch_a1", "2026-10-29 12:10:32", "49.90", "a@example.com", "201", "pi_a1")
            + "\n"
            + pay_row("ch_a2", "2026-10-29 12:10:34", "49.90", "a@example.com", "202", "pi_a2")
            + "\n",
        )
        orders = self.write(
            "o.csv",
            ORDER_HEADER
            + "\n"
            + order_row("201", "processing", "a@example.com", "49.90", "2026-10-29 12:10:32", "ch_a1", "pi_a1")
            + "\n"
            + order_row("202", "processing", "a@example.com", "49.90", "2026-10-29 12:10:34", "ch_a2", "pi_a2")
            + "\n",
        )
        out = self.run_check(payments, orders)
        self.assertIn("A look at this", out)
        self.assertNotIn("\nB\n", "\n" + out)
        self.assertIn("ch_a1", out)
        self.assertIn("ch_a2", out)
        self.assertIn("still open extra 49.90 EUR", out)

    def test_case_b_one_order_two_payments(self) -> None:
        payments = self.write(
            "p.csv",
            PAY_HEADER
            + "\n"
            + pay_row("ch_b1", "2026-12-21 10:00:00", "50.00", "b@example.com", "301", "pi_b1")
            + "\n"
            + pay_row("ch_b2", "2026-12-21 10:03:10", "50.00", "b@example.com", "301", "pi_b2")
            + "\n",
        )
        orders = self.write(
            "o.csv",
            ORDER_HEADER
            + "\n"
            + order_row("301", "processing", "b@example.com", "50.00", "2026-12-21 10:03:10", "ch_b2", "pi_b2")
            + "\n",
        )
        out = self.run_check(payments, orders)
        self.assertIn("\nB\n", "\n" + out)
        self.assertNotIn("A look at this\n", out)
        self.assertIn("ch_b1", out)
        self.assertIn("ch_b2", out)
        self.assertIn("still open extra 50.00 EUR", out)

    def test_case_c_captured_order_failed(self) -> None:
        payments = self.write(
            "p.csv",
            PAY_HEADER
            + "\n"
            + pay_row("ch_c1", "2026-12-21 11:00:00", "50.00", "c@example.com", "401", "pi_c1")
            + "\n",
        )
        orders = self.write(
            "o.csv",
            ORDER_HEADER
            + "\n"
            + order_row("401", "failed", "c@example.com", "50.00", "2026-12-21 11:00:00", "", "", "no")
            + "\n",
        )
        out = self.run_check(payments, orders)
        self.assertIn("\nC\n", "\n" + out)
        self.assertIn("ch_c1", out)
        self.assertIn("orders 401", out)

    def test_case_c_pending(self) -> None:
        payments = self.write(
            "p.csv",
            PAY_HEADER
            + "\n"
            + pay_row("ch_c2", "2026-12-21 11:10:00", "50.00", "c@example.com", "402", "pi_c2")
            + "\n",
        )
        orders = self.write(
            "o.csv",
            ORDER_HEADER
            + "\n"
            + order_row("402", "pending", "c@example.com", "50.00", "2026-12-21 11:10:00")
            + "\n",
        )
        out = self.run_check(payments, orders)
        self.assertIn("\nC\n", "\n" + out)

    def test_two_wanted_purchases_hours_apart(self) -> None:
        payments = self.write(
            "p.csv",
            PAY_HEADER
            + "\n"
            + pay_row("ch_ok1", "2026-10-01 09:00:00", "20.00", "ok@example.com", "501", "pi_ok1")
            + "\n"
            + pay_row("ch_ok2", "2026-10-01 12:00:00", "20.00", "ok@example.com", "502", "pi_ok2")
            + "\n",
        )
        orders = self.write(
            "o.csv",
            ORDER_HEADER
            + "\n"
            + order_row("501", "processing", "ok@example.com", "20.00", "2026-10-01 09:00:00", "ch_ok1", "pi_ok1")
            + "\n"
            + order_row("502", "processing", "ok@example.com", "20.00", "2026-10-01 12:00:00", "ch_ok2", "pi_ok2")
            + "\n",
        )
        out = self.run_check(payments, orders)
        self.assertIn("cases: 0", out)
        self.assertNotIn("wrong", out.lower())

    def test_subscription_renewals(self) -> None:
        payments = self.write(
            "p.csv",
            PAY_HEADER
            + "\n"
            + pay_row(
                "ch_re1",
                "2026-11-01 08:00:00",
                "15.00",
                "renew@example.com",
                "601",
                "pi_re1",
                kind="recurring",
            )
            + "\n"
            + pay_row(
                "ch_re2",
                "2026-11-01 08:05:00",
                "15.00",
                "renew@example.com",
                "602",
                "pi_re2",
                kind="recurring",
            )
            + "\n",
        )
        orders = self.write(
            "o.csv",
            ORDER_HEADER
            + "\n"
            + order_row("601", "processing", "renew@example.com", "15.00", "2026-11-01 08:00:00", "ch_re1", "pi_re1")
            + "\n"
            + order_row("602", "processing", "renew@example.com", "15.00", "2026-11-01 08:05:00", "ch_re2", "pi_re2")
            + "\n",
        )
        out = self.run_check(payments, orders)
        self.assertIn("cases: 0", out)

    def test_refunded_second_payment(self) -> None:
        payments = self.write(
            "p.csv",
            PAY_HEADER
            + "\n"
            + pay_row("ch_rf1", "2026-10-15 14:00:00", "30.00", "rf@example.com", "701", "pi_rf1")
            + "\n"
            + pay_row(
                "ch_rf2",
                "2026-10-15 14:02:00",
                "30.00",
                "rf@example.com",
                "701",
                "pi_rf2",
                refunded="30.00",
            )
            + "\n",
        )
        orders = self.write(
            "o.csv",
            ORDER_HEADER
            + "\n"
            + order_row("701", "processing", "rf@example.com", "30.00", "2026-10-15 14:00:00", "ch_rf1", "pi_rf1")
            + "\n",
        )
        out = self.run_check(payments, orders)
        self.assertIn("cases: 0", out)

    def test_partial_refund_still_open(self) -> None:
        payments = self.write(
            "p.csv",
            PAY_HEADER
            + "\n"
            + pay_row("ch_pr1", "2026-10-15 14:00:00", "30.00", "pr@example.com", "711", "pi_pr1")
            + "\n"
            + pay_row(
                "ch_pr2",
                "2026-10-15 14:02:00",
                "30.00",
                "pr@example.com",
                "711",
                "pi_pr2",
                refunded="10.00",
            )
            + "\n",
        )
        orders = self.write(
            "o.csv",
            ORDER_HEADER
            + "\n"
            + order_row("711", "processing", "pr@example.com", "30.00", "2026-10-15 14:00:00", "ch_pr1", "pi_pr1")
            + "\n",
        )
        out = self.run_check(payments, orders)
        self.assertIn("\nB\n", "\n" + out)
        self.assertIn("refunded 10.00 open 20.00", out)
        self.assertIn("still open extra 20.00 EUR", out)

    def test_uncaptured_authorisation(self) -> None:
        payments = self.write(
            "p.csv",
            PAY_HEADER
            + "\n"
            + pay_row(
                "ch_au1",
                "2026-10-16 16:00:00",
                "40.00",
                "au@example.com",
                "801",
                "pi_au1",
                captured_amt="0.00",
                captured="false",
                status="requires_capture",
            )
            + "\n"
            + pay_row("ch_au2", "2026-10-16 16:01:00", "40.00", "au@example.com", "802", "pi_au2")
            + "\n",
        )
        orders = self.write(
            "o.csv",
            ORDER_HEADER
            + "\n"
            + order_row("801", "on-hold", "au@example.com", "40.00", "2026-10-16 16:00:00", "ch_au1", "pi_au1", "no")
            + "\n"
            + order_row("802", "processing", "au@example.com", "40.00", "2026-10-16 16:01:00", "ch_au2", "pi_au2")
            + "\n",
        )
        out = self.run_check(payments, orders)
        self.assertIn("cases: 0", out)

    def test_two_shops_one_stripe_account(self) -> None:
        payments = self.write(
            "p.csv",
            PAY_HEADER
            + "\n"
            + pay_row("ch_s1", "2026-10-29 12:10:32", "49.90", "a@example.com", "201", "pi_s1")
            + "\n"
            + pay_row(
                "ch_s2",
                "2026-10-29 12:10:33",
                "49.90",
                "a@example.com",
                "901",
                "pi_s2",
                site="https://shop-two.example",
            )
            + "\n",
        )
        orders = self.write(
            "o.csv",
            ORDER_HEADER
            + "\n"
            + order_row("201", "processing", "a@example.com", "49.90", "2026-10-29 12:10:32", "ch_s1", "pi_s1")
            + "\n"
            + order_row("901", "processing", "a@example.com", "49.90", "2026-10-29 12:10:33", "ch_s2", "pi_s2")
            + "\n",
        )
        out = self.run_check(payments, orders)
        self.assertIn("cases: 0", out)
        self.assertNotIn("A look at this\n", out)

    def test_jpy_without_cents(self) -> None:
        payments = self.write(
            "p.csv",
            PAY_HEADER
            + "\n"
            + pay_row(
                "ch_j1",
                "2026-10-20 10:00:00",
                "5000",
                "jp@example.com",
                "1001",
                "pi_j1",
                refunded="0",
                captured_amt="5000",
                currency="JPY",
            )
            + "\n"
            + pay_row(
                "ch_j2",
                "2026-10-20 10:02:00",
                "5000",
                "jp@example.com",
                "1001",
                "pi_j2",
                refunded="0",
                captured_amt="5000",
                currency="JPY",
            )
            + "\n",
        )
        orders = self.write(
            "o.csv",
            ORDER_HEADER
            + "\n"
            + order_row(
                "1001",
                "processing",
                "jp@example.com",
                "5000",
                "2026-10-20 10:02:00",
                "ch_j2",
                "pi_j2",
                currency="JPY",
            )
            + "\n",
        )
        out = self.run_check(payments, orders)
        self.assertIn("\nB\n", "\n" + out)
        self.assertIn("5000 JPY", out)
        self.assertNotIn("5000.00", out)
        self.assertIn("still open extra 5000 JPY", out)

    def test_semicolon_and_comma_amount(self) -> None:
        pay_text = (
            "id;created;amount;amount_refunded;amount_captured;currency;captured;"
            "customer_email;payment_intent;status;metadata\n"
            'ch_sc1;2026-12-21 10:00:00;50,00;0,00;50,00;EUR;true;sc@example.com;pi_sc1;succeeded;'
            '"{""order_id"":""301"",""customer_email"":""sc@example.com"",'
            '""site_url"":""https://shop-one.example"",""payment_type"":""single""}"\n'
            'ch_sc2;2026-12-21 10:03:10;50,00;0,00;50,00;EUR;true;sc@example.com;pi_sc2;succeeded;'
            '"{""order_id"":""301"",""customer_email"":""sc@example.com"",'
            '""site_url"":""https://shop-one.example"",""payment_type"":""single""}"\n'
        )
        order_text = (
            "order_id;status;billing_email;total;currency;date_created;"
            "transaction_id;stripe_intent_id;stripe_charge_captured;payment_method\n"
            "301;processing;sc@example.com;50,00;EUR;2026-12-21 10:03:10;ch_sc2;pi_sc2;yes;stripe\n"
        )
        payments = self.write("semi_p.csv", pay_text)
        orders = self.write("semi_o.csv", order_text)
        out = self.run_check(payments, orders)
        self.assertIn("\nB\n", "\n" + out)
        self.assertIn("50.00 EUR", out)

    def test_named_dashboard_columns(self) -> None:
        payments = self.write(
            "dash.csv",
            "Payment ID,When,Gross,Currency code,Was captured,Buyer,Intent,Order meta,Site meta,Type meta\n"
            "ch_d1,2026-12-21 10:00:00,50.00,EUR,true,d@example.com,pi_d1,301,https://shop-one.example,single\n"
            "ch_d2,2026-12-21 10:03:10,50.00,EUR,true,d@example.com,pi_d2,301,https://shop-one.example,single\n",
        )
        orders = self.write(
            "o.csv",
            ORDER_HEADER
            + "\n"
            + order_row("301", "processing", "d@example.com", "50.00", "2026-12-21 10:03:10", "ch_d2", "pi_d2")
            + "\n",
        )
        out = self.run_check(
            payments,
            orders,
            [
                "--id-column",
                "Payment ID",
                "--created-column",
                "When",
                "--amount-column",
                "Gross",
                "--currency-column",
                "Currency code",
                "--captured-column",
                "Was captured",
                "--email-column",
                "Buyer",
                "--intent-column",
                "Intent",
                "--meta-order-id-column",
                "Order meta",
                "--meta-site-column",
                "Site meta",
                "--meta-type-column",
                "Type meta",
            ],
        )
        self.assertIn("\nB\n", "\n" + out)
        self.assertIn("ch_d1", out)

    def test_minor_units(self) -> None:
        payments = self.write(
            "p.csv",
            "id,created,amount,amount_refunded,currency,captured,customer_email,payment_intent,status,metadata\n"
            'ch_m1,1700000000,5000,0,eur,true,m@example.com,pi_m1,succeeded,'
            '"{""order_id"":""301"",""customer_email"":""m@example.com"",'
            '""site_url"":""https://shop-one.example"",""payment_type"":""single""}"\n'
            'ch_m2,1700000180,5000,0,eur,true,m@example.com,pi_m2,succeeded,'
            '"{""order_id"":""301"",""customer_email"":""m@example.com"",'
            '""site_url"":""https://shop-one.example"",""payment_type"":""single""}"\n',
        )
        orders = self.write(
            "o.csv",
            ORDER_HEADER
            + "\n"
            + order_row("301", "processing", "m@example.com", "50.00", "2023-11-14 22:13:20", "ch_m2", "pi_m2")
            + "\n",
        )
        out = self.run_check(payments, orders, ["--amount-unit", "minor"])
        self.assertIn("50.00 EUR", out)
        self.assertIn("\nB\n", "\n" + out)

    def test_window_option(self) -> None:
        payments = self.write(
            "p.csv",
            PAY_HEADER
            + "\n"
            + pay_row("ch_w1", "2026-10-29 12:00:00", "49.90", "a@example.com", "201", "pi_w1")
            + "\n"
            + pay_row("ch_w2", "2026-10-29 12:40:00", "49.90", "a@example.com", "202", "pi_w2")
            + "\n",
        )
        orders = self.write(
            "o.csv",
            ORDER_HEADER
            + "\n"
            + order_row("201", "processing", "a@example.com", "49.90", "2026-10-29 12:00:00", "ch_w1", "pi_w1")
            + "\n"
            + order_row("202", "processing", "a@example.com", "49.90", "2026-10-29 12:40:00", "ch_w2", "pi_w2")
            + "\n",
        )
        out_default = self.run_check(payments, orders)
        self.assertIn("cases: 0", out_default)
        out_wide = self.run_check(payments, orders, ["--window-minutes", "45"])
        self.assertIn("A look at this", out_wide)

    def test_empty_files(self) -> None:
        payments = self.write("p.csv", PAY_HEADER + "\n")
        orders = self.write("o.csv", ORDER_HEADER + "\n")
        out = self.run_check(payments, orders)
        self.assertIn("cases: 0", out)

    def test_innocent_sample_rows_not_wrong(self) -> None:
        out = self.run_check(check.SAMPLE_PAYMENTS, check.SAMPLE_ORDERS)
        self.assertNotIn("ch_madeup_ok1", out)
        self.assertNotIn("ch_madeup_re1", out)
        self.assertNotIn("ch_madeup_rf2", out)
        self.assertNotIn("ch_madeup_au1", out)
        self.assertNotIn("wrong", out.lower())
        self.assertIn("do not refund before looking at both payments at Stripe", out)
        self.assertIn("plugin was not run", out)


if __name__ == "__main__":
    unittest.main()
