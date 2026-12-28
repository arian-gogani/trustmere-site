#!/usr/bin/env python3
"""Tests on invented rows in the real Shopware and Mollie shapes.

python3 -I test_check.py
The plugin was not run.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import check  # noqa: E402


PREFIX = check.PREFIX


def write_csv(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


class CheckTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.shop = check.load_shop(check.SAMPLE_SHOP)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def path(self, name: str) -> str:
        return os.path.join(self.tmp.name, name)

    def test_comma_file_finds_matching_refunds(self) -> None:
        rows = check.read_csv(check.SAMPLE_CSV)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["order_number"], "10042")
        self.assertEqual(rows[0]["amount"], Decimal("49.90"))
        self.assertEqual(rows[1]["order_number"], "10044")

    def test_semicolon_file_and_german_amount(self) -> None:
        path = self.path("semicolon.csv")
        write_csv(
            path,
            "Date;Omschrijving;Uitbetalingsbedrag;Uitbetalingsvaluta\n"
            "2026-08-12 10:00:00;%s10042;-49,90;EUR\n"
            "2026-08-13 11:00:00;%s10044;-25,00;EUR\n" % (PREFIX, PREFIX),
        )
        rows = check.read_csv(path)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["amount"], Decimal("49.90"))
        self.assertEqual(rows[1]["amount"], Decimal("25.00"))

    def test_wrong_refund_same_payment_id(self) -> None:
        self.assertEqual(check.classify("10042", self.shop), check.LIKELY_WRONG)

    def test_right_refund_two_paid_payments(self) -> None:
        self.assertEqual(check.classify("10044", self.shop), check.LIKELY_RIGHT)

    def test_csv_without_shop_is_not_enough_data(self) -> None:
        rows = check.read_csv(check.SAMPLE_CSV)
        text = check.report(rows, None)
        self.assertIn("not enough data: 2", text)
        self.assertIn("likely wrong: 0", text)
        self.assertIn("likely right: 0", text)

    def test_empty_file_finds_nothing(self) -> None:
        path = self.path("empty.csv")
        write_csv(path, "")
        rows = check.read_csv(path)
        self.assertEqual(rows, [])
        text = check.report(rows, None)
        self.assertIn("matching refunds: 0", text)
        self.assertIn("sum: 0.00 EUR", text)

    def test_header_only_file_finds_nothing(self) -> None:
        path = self.path("header.csv")
        write_csv(path, "Date,Omschrijving,Uitbetalingsbedrag\n")
        self.assertEqual(check.read_csv(path), [])

    def test_unknown_columns_need_options(self) -> None:
        path = self.path("odd.csv")
        write_csv(path, 'When,Note,Value\n2026-08-12,%s10042,"-49,90"\n' % PREFIX)
        with self.assertRaises(SystemExit):
            check.read_csv(path)
        rows = check.read_csv(path, description_column="Note", amount_column="Value", date_column="When")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["amount"], Decimal("49.90"))

    def test_return_refunded_twice(self) -> None:
        conn = check.connect_shop(self.shop)
        doubles = check.double_return_refunds(conn)
        shared = check.shared_payment_hits(conn)
        conn.close()
        self.assertEqual(len(doubles), 1)
        self.assertEqual(doubles[0]["order_number"], "10046")
        self.assertEqual(doubles[0]["refund_count"], 2)
        self.assertEqual(len(shared), 1)
        self.assertEqual(shared[0]["order_number"], "10042")
        self.assertEqual(shared[0]["mollie_payment_id"], "tr_madeup_9f3a")

    def test_sql_file_is_select_only(self) -> None:
        self.assertTrue(check.sql_is_select_only(os.path.join(HERE, "queries.sql")))

    def test_parse_german_and_english_amounts(self) -> None:
        self.assertEqual(check.parse_amount("49,90"), Decimal("49.90"))
        self.assertEqual(check.parse_amount("-49,90"), Decimal("-49.90"))
        self.assertEqual(check.parse_amount("1.234,56"), Decimal("1234.56"))
        self.assertEqual(check.parse_amount("-25.00"), Decimal("-25.00"))

    def test_default_output_matches_output_txt(self) -> None:
        rows = check.read_csv(check.SAMPLE_CSV)
        text = check.report(rows, self.shop)
        with open(os.path.join(HERE, "output.txt"), encoding="utf-8") as handle:
            self.assertEqual(text, handle.read())

    def test_bundled_run_keeps_right_and_wrong_apart(self) -> None:
        rows = check.read_csv(check.SAMPLE_CSV)
        text = check.report(rows, self.shop)
        self.assertIn("likely wrong", text)
        self.assertIn("likely right", text)
        self.assertIn("order 10042 payment tr_madeup_9f3a", text)
        self.assertIn("order 10046 return cccccccccccccccccccccccccccccc46 refunds 2", text)
        self.assertIn("plugin was not run", text)
        self.assertNotIn("order 10044 payment", text)


if __name__ == "__main__":
    unittest.main()
