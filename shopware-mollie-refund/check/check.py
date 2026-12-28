#!/usr/bin/env python3
"""Read-only check for Shopware Mollie refunds of paid orders.

Standard library only. python3 -I check.py
Reads a Mollie CSV. Optional shop JSON classifies right and wrong refunds.
Never writes a shop database, never calls Mollie or Shopware.
The plugin was not run.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sqlite3
import sys
from decimal import Decimal, InvalidOperation

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE_CSV = os.path.join(HERE, "sample", "refunds.csv")
SAMPLE_SHOP = os.path.join(HERE, "sample", "shop.json")
PREFIX = "Automatic refund of superseded duplicate payment for order "
LIVE_VERSION = "0fa91ce3e96a4bc2be4bd9ce752c3425"

DESCRIPTION_NAMES = ("Description", "Omschrijving", "description")
AMOUNT_NAMES = ("Amount", "Uitbetalingsbedrag", "amount")
DATE_NAMES = ("Date", "Datum", "date")
ID_NAMES = ("ID", "Transactie referentie", "id")

LIKELY_WRONG = "likely wrong"
LIKELY_RIGHT = "likely right"
NOT_ENOUGH = "not enough data"


def money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"))


def parse_amount(raw: str) -> Decimal:
    text = (raw or "").strip().replace(" ", "").replace("\u00a0", "")
    if not text:
        raise ValueError("empty amount")
    negative = text.startswith("-")
    if text[0] in "+-":
        text = text[1:]
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(",", ".")
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("bad amount: %s" % raw) from exc
    if negative:
        value = -value
    return money(value)


def sniff_delimiter(sample: str) -> str:
    first = ""
    for line in sample.splitlines():
        if line.strip():
            first = line
            break
    if first.count(";") > first.count(","):
        return ";"
    return ","


def pick_column(headers: list[str], wanted: str | None, names: tuple[str, ...], label: str) -> str:
    if wanted:
        for header in headers:
            if header == wanted:
                return header
        raise SystemExit("column not in file: %s" % wanted)
    lower = {header.lower(): header for header in headers}
    for name in names:
        if name in headers:
            return name
        found = lower.get(name.lower())
        if found:
            return found
    raise SystemExit(
        "could not find the %s column. Name it with --%s-column. Headers: %s"
        % (label, label, ", ".join(headers))
    )


def read_csv(
    path: str,
    description_column: str | None = None,
    amount_column: str | None = None,
    date_column: str | None = None,
    id_column: str | None = None,
) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as handle:
        raw = handle.read()
    if not raw.strip():
        return []
    delimiter = sniff_delimiter(raw)
    reader = csv.DictReader(raw.splitlines(), delimiter=delimiter)
    headers = list(reader.fieldnames or [])
    if not headers:
        return []
    desc_col = pick_column(headers, description_column, DESCRIPTION_NAMES, "description")
    amount_col = pick_column(headers, amount_column, AMOUNT_NAMES, "amount")
    date_col = None
    try:
        date_col = pick_column(headers, date_column, DATE_NAMES, "date")
    except SystemExit:
        if date_column:
            raise
    id_col = None
    try:
        id_col = pick_column(headers, id_column, ID_NAMES, "id")
    except SystemExit:
        if id_column:
            raise
    rows = []
    for item in reader:
        description = (item.get(desc_col) or "").strip()
        if not description.startswith(PREFIX):
            continue
        order_number = description[len(PREFIX) :].strip()
        amount = parse_amount(item.get(amount_col) or "")
        rows.append(
            {
                "order_number": order_number,
                "date": (item.get(date_col) or "").strip() if date_col else "",
                "amount": abs(amount),
                "currency": (item.get("Uitbetalingsvaluta") or item.get("Currency") or item.get("currency") or "EUR").strip()
                or "EUR",
                "refund_id": (item.get(id_col) or "").strip() if id_col else "",
                "description": description,
            }
        )
    return rows


def payment_id_from_fields(custom_fields: object) -> str:
    if not isinstance(custom_fields, dict):
        return ""
    mollie = custom_fields.get("mollie_payments")
    if not isinstance(mollie, dict):
        return ""
    for key in ("id", "payment_id"):
        value = mollie.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    order_id = mollie.get("order_id")
    if isinstance(order_id, str) and order_id.startswith("tr_"):
        return order_id
    return ""


def load_shop(path: str | None) -> dict | None:
    if path is None:
        return None
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def transactions_by_order(shop: dict) -> dict[str, list[str]]:
    orders = {row["id"]: row["order_number"] for row in shop.get("orders", [])}
    grouped: dict[str, list[str]] = {}
    for txn in shop.get("transactions", []):
        if txn.get("version_id") and txn.get("version_id") != LIVE_VERSION:
            continue
        number = orders.get(txn.get("order_id"))
        if not number:
            continue
        payment_id = payment_id_from_fields(txn.get("custom_fields"))
        grouped.setdefault(number, []).append(payment_id)
    return grouped


def classify(order_number: str, shop: dict | None) -> str:
    if shop is None:
        return NOT_ENOUGH
    ids = [pid for pid in transactions_by_order(shop).get(order_number, []) if pid]
    if len(ids) < 2:
        return NOT_ENOUGH
    counts: dict[str, int] = {}
    for pid in ids:
        counts[pid] = counts.get(pid, 0) + 1
    if any(n >= 2 for n in counts.values()):
        return LIKELY_WRONG
    if len(counts) >= 2:
        return LIKELY_RIGHT
    return NOT_ENOUGH


def connect_shop(shop: dict) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE `order` (id TEXT, version_id TEXT, order_number TEXT)")
    conn.execute(
        "CREATE TABLE order_transaction (id TEXT, version_id TEXT, order_id TEXT, order_version_id TEXT, custom_fields TEXT)"
    )
    conn.execute(
        "CREATE TABLE order_return (id TEXT, version_id TEXT, order_id TEXT, order_version_id TEXT)"
    )
    conn.execute(
        "CREATE TABLE mollie_refund (id TEXT, order_id TEXT, order_version_id TEXT, mollie_refund_id TEXT, public_description TEXT, internal_description TEXT)"
    )
    for row in shop.get("orders", []):
        conn.execute(
            "INSERT INTO `order` VALUES (?, ?, ?)",
            (row["id"], row["version_id"], row["order_number"]),
        )
    for row in shop.get("transactions", []):
        conn.execute(
            "INSERT INTO order_transaction VALUES (?, ?, ?, ?, ?)",
            (
                row["id"],
                row["version_id"],
                row["order_id"],
                row["order_version_id"],
                json.dumps(row.get("custom_fields") or {}),
            ),
        )
    for row in shop.get("returns", []):
        conn.execute(
            "INSERT INTO order_return VALUES (?, ?, ?, ?)",
            (row["id"], row["version_id"], row["order_id"], row["order_version_id"]),
        )
    for row in shop.get("mollie_refunds", []):
        conn.execute(
            "INSERT INTO mollie_refund VALUES (?, ?, ?, ?, ?, ?)",
            (
                row["id"],
                row["order_id"],
                row["order_version_id"],
                row.get("mollie_refund_id"),
                row.get("public_description"),
                row.get("internal_description"),
            ),
        )
    return conn


def sqlite_payment_id_sql() -> str:
    return (
        "COALESCE("
        "NULLIF(json_extract(t.custom_fields, '$.mollie_payments.id'), ''),"
        "NULLIF(json_extract(t.custom_fields, '$.mollie_payments.payment_id'), ''),"
        "CASE WHEN json_extract(t.custom_fields, '$.mollie_payments.order_id') LIKE 'tr$_%' ESCAPE '$' "
        "THEN json_extract(t.custom_fields, '$.mollie_payments.order_id') ELSE NULL END"
        ")"
    )


def shared_payment_hits(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    payment = sqlite_payment_id_sql()
    sql = (
        "SELECT o.order_number, o.id AS order_id, %s AS mollie_payment_id, COUNT(*) AS transaction_count "
        "FROM order_transaction AS t "
        "INNER JOIN `order` AS o ON o.id = t.order_id AND o.version_id = t.order_version_id "
        "WHERE t.version_id = ? AND o.version_id = ? "
        "GROUP BY o.id, o.version_id, o.order_number, %s "
        "HAVING mollie_payment_id IS NOT NULL AND mollie_payment_id <> '' AND COUNT(*) >= 2 "
        "ORDER BY o.order_number, mollie_payment_id" % (payment, payment)
    )
    return conn.execute(sql, (LIVE_VERSION, LIVE_VERSION)).fetchall()


def double_return_refunds(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    sql = (
        "SELECT o.order_number, r.id AS return_id, COUNT(mr.id) AS refund_count "
        "FROM order_return AS r "
        "INNER JOIN `order` AS o ON o.id = r.order_id AND o.version_id = r.order_version_id "
        "INNER JOIN mollie_refund AS mr ON mr.order_id = r.order_id AND mr.order_version_id = r.order_version_id "
        "WHERE r.version_id = ? AND r.order_version_id = ? "
        "GROUP BY o.order_number, r.id "
        "HAVING COUNT(mr.id) > 1 "
        "ORDER BY o.order_number, r.id"
    )
    return conn.execute(sql, (LIVE_VERSION, LIVE_VERSION)).fetchall()


def sql_is_select_only(path: str) -> bool:
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    stripped = re.sub(r"--.*?$", "", text, flags=re.M)
    statements = [part.strip() for part in stripped.split(";") if part.strip()]
    if not statements:
        return False
    banned = re.compile(
        r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|TRUNCATE|GRANT|REVOKE|INTO)\b",
        re.I,
    )
    for statement in statements:
        if not statement.upper().startswith("SELECT"):
            return False
        if banned.search(statement):
            return False
    return True


def report(refunds: list[dict], shop: dict | None) -> str:
    lines = []
    total = Decimal("0.00")
    currency = "EUR"
    counts = {LIKELY_WRONG: 0, LIKELY_RIGHT: 0, NOT_ENOUGH: 0}
    for row in refunds:
        verdict = classify(row["order_number"], shop)
        counts[verdict] += 1
        total += row["amount"]
        currency = row["currency"] or currency
        lines.append(
            "refund %s %s %s %s  %s"
            % (row["order_number"], row["date"], row["amount"], row["currency"], row["description"])
        )
        lines.append("  %s" % verdict)
    lines.append("matching refunds: %d" % len(refunds))
    lines.append("sum: %s %s" % (total, currency))
    lines.append("likely wrong: %d" % counts[LIKELY_WRONG])
    lines.append("likely right: %d" % counts[LIKELY_RIGHT])
    lines.append("not enough data: %d" % counts[NOT_ENOUGH])
    if shop is not None:
        conn = connect_shop(shop)
        shared = shared_payment_hits(conn)
        doubles = double_return_refunds(conn)
        conn.close()
        lines.append("shared payment id orders: %d" % len(shared))
        for hit in shared:
            lines.append(
                "  order %s payment %s transactions %d"
                % (hit["order_number"], hit["mollie_payment_id"], hit["transaction_count"])
            )
        lines.append("returns with more than one refund: %d" % len(doubles))
        for hit in doubles:
            lines.append(
                "  order %s return %s refunds %d"
                % (hit["order_number"], hit["return_id"], hit["refund_count"])
            )
    else:
        lines.append("shared payment id orders: not enough data")
        lines.append("returns with more than one refund: not enough data")
    lines.append("plugin was not run")
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Find Shopware Mollie refunds of paid orders.")
    parser.add_argument("csv_path", nargs="?", default=None)
    parser.add_argument("--shop", default=None, help="optional invented or exported shop JSON")
    parser.add_argument("--description-column", default=None)
    parser.add_argument("--amount-column", default=None)
    parser.add_argument("--date-column", default=None)
    parser.add_argument("--id-column", default=None)
    parser.add_argument("--print-sql", action="store_true")
    return parser


def main(argv: list[str]) -> int:
    parser = build_parser()
    args = parser.parse_args(argv[1:])
    if args.print_sql:
        path = os.path.join(HERE, "queries.sql")
        with open(path, encoding="utf-8") as handle:
            sys.stdout.write(handle.read())
        return 0
    csv_path = args.csv_path
    shop_path = args.shop
    if csv_path is None:
        csv_path = SAMPLE_CSV
        if shop_path is None:
            shop_path = SAMPLE_SHOP
    refunds = read_csv(
        csv_path,
        description_column=args.description_column,
        amount_column=args.amount_column,
        date_column=args.date_column,
        id_column=args.id_column,
    )
    shop = load_shop(shop_path)
    sys.stdout.write(report(refunds, shop))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
