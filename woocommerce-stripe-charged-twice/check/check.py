#!/usr/bin/env python3
"""Read-only check for WooCommerce Stripe payments that may have charged twice.

Standard library only. python3 -I check.py PAYMENTS.csv ORDERS.csv
Never writes a shop database, never calls Stripe or WooCommerce.
The plugin was not run. Look at both payments at Stripe before any refund.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE_PAYMENTS = os.path.join(HERE, "sample", "payments.csv")
SAMPLE_ORDERS = os.path.join(HERE, "sample", "orders.csv")

ZERO_DECIMAL = frozenset(
    {
        "BIF",
        "CLP",
        "DJF",
        "GNF",
        "JPY",
        "KMF",
        "KRW",
        "MGA",
        "PYG",
        "RWF",
        "UGX",
        "VND",
        "VUV",
        "XAF",
        "XOF",
        "XPF",
    }
)

PAID_STATUSES = frozenset(
    {"processing", "completed", "wc-processing", "wc-completed", "on-hold", "wc-on-hold"}
)
WEAK_STATUSES = frozenset(
    {
        "failed",
        "pending",
        "cancelled",
        "canceled",
        "wc-failed",
        "wc-pending",
        "wc-cancelled",
        "wc-canceled",
        "checkout-draft",
        "wc-checkout-draft",
    }
)

# Proven names first. Dashboard header strings are not in Stripe help pages,
# so those sit later and can be named with an option.
PAYMENT_ID_NAMES = ("id", "charge_id", "source_id")
INTENT_NAMES = ("payment_intent", "payment_intent_id")
AMOUNT_NAMES = ("amount", "gross", "customer_facing_amount")
REFUNDED_NAMES = ("amount_refunded",)
CAPTURED_AMOUNT_NAMES = ("amount_captured",)
CURRENCY_NAMES = ("currency", "customer_facing_currency")
CREATED_NAMES = ("created", "created_utc", "charge_created_utc", "charge_created")
CAPTURED_NAMES = ("captured",)
EMAIL_NAMES = ("customer_email", "receipt_email")
STATUS_NAMES = ("status",)
CATEGORY_NAMES = ("reporting_category",)
SUBSCRIPTION_NAMES = ("subscription_id",)
INVOICE_NAMES = ("invoice_id",)
METADATA_NAMES = ("metadata",)
ORDER_ID_META = ("order_id", "payment_metadata[order_id]")
SITE_META = ("site_url", "payment_metadata[site_url]")
EMAIL_META = ("customer_email", "payment_metadata[customer_email]")
TYPE_META = ("payment_type", "payment_metadata[payment_type]")

ORDER_ID_NAMES = ("order_id", "id", "ID")
ORDER_STATUS_NAMES = ("status", "post_status")
ORDER_EMAIL_NAMES = ("billing_email", "_billing_email")
ORDER_TOTAL_NAMES = ("total", "total_amount", "order_total", "_order_total")
ORDER_CURRENCY_NAMES = ("currency", "order_currency", "_order_currency")
ORDER_DATE_NAMES = ("date_created", "date_created_gmt", "post_date_gmt", "created")
ORDER_TXN_NAMES = ("transaction_id", "_transaction_id")
ORDER_INTENT_NAMES = ("stripe_intent_id", "_stripe_intent_id")
ORDER_CAPTURED_NAMES = ("stripe_charge_captured", "_stripe_charge_captured")
ORDER_METHOD_NAMES = ("payment_method", "_payment_method")


def money_places(currency: str) -> int:
    return 0 if currency.upper() in ZERO_DECIMAL else 2


def quantize(value: Decimal, currency: str) -> Decimal:
    places = money_places(currency)
    return value.quantize(Decimal("1") if places == 0 else Decimal("0.01"))


def format_money(value: Decimal, currency: str) -> str:
    q = quantize(value, currency)
    if money_places(currency) == 0:
        return str(int(q))
    return format(q, "f")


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
        left, _, right = text.partition(",")
        if right.isdigit() and len(right) <= 2:
            text = left + "." + right
        else:
            text = text.replace(",", "")
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("bad amount: %s" % raw) from exc
    if negative:
        value = -value
    return value


def sniff_delimiter(sample: str) -> str:
    first = ""
    for line in sample.splitlines():
        if line.strip():
            first = line
            break
    if first.count(";") > first.count(","):
        return ";"
    return ","


def pick_column(
    headers: list[str], wanted: str | None, names: tuple[str, ...], label: str, required: bool
) -> str | None:
    if wanted:
        for header in headers:
            if header == wanted:
                return header
        raise SystemExit("column not in file: %s" % wanted)
    lower = {h.lower(): h for h in headers}
    for name in names:
        if name in headers:
            return name
        if name.lower() in lower:
            return lower[name.lower()]
    if required:
        raise SystemExit(
            "need a %s column. Name it with an option. Headers: %s"
            % (label, ", ".join(headers))
        )
    return None


def read_csv(path: str) -> tuple[list[str], list[dict[str, str]]]:
    with open(path, encoding="utf-8-sig", newline="") as handle:
        sample = handle.read(4096)
        handle.seek(0)
        delimiter = sniff_delimiter(sample)
        reader = csv.DictReader(handle, delimiter=delimiter)
        if not reader.fieldnames:
            return [], []
        headers = [h if h is not None else "" for h in reader.fieldnames]
        rows = []
        for raw in reader:
            rows.append({(k if k is not None else ""): (v or "") for k, v in raw.items()})
        return headers, rows


def parse_time(raw: str) -> datetime | None:
    text = (raw or "").strip()
    if not text:
        return None
    if text.isdigit():
        return datetime.fromtimestamp(int(text), tz=timezone.utc)
    cleaned = text.replace(" UTC", "").replace("Z", "+00:00")
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M:%S.%f",
        "%Y-%m-%d",
    ):
        try:
            dt = datetime.strptime(cleaned[:26].replace("+00:00", ""), fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def truthy(raw: str) -> bool | None:
    text = (raw or "").strip().lower()
    if text in ("",):
        return None
    if text in ("1", "true", "yes", "y"):
        return True
    if text in ("0", "false", "no", "n"):
        return False
    return None


def meta_from_row(row: dict[str, str], headers: list[str], key: str, named: str | None) -> str:
    if named:
        return (row.get(named) or "").strip()
    blob = ""
    for name in METADATA_NAMES:
        if name in row and row[name].strip().startswith("{"):
            blob = row[name]
            break
    if blob:
        try:
            data = json.loads(blob)
        except json.JSONDecodeError:
            data = {}
        if isinstance(data, dict) and key in data and data[key] is not None:
            return str(data[key]).strip()
    for name in (
        key,
        "payment_metadata[%s]" % key,
    ):
        if name in row:
            return (row.get(name) or "").strip()
        for header in headers:
            if header.lower() == name.lower():
                return (row.get(header) or "").strip()
    return ""


def amount_is_minor(raw: str, currency: str, unit: str) -> bool:
    if unit == "minor":
        return True
    if unit == "major":
        return False
    text = (raw or "").strip()
    if "." in text or ("," in text and text.rsplit(",", 1)[-1].isdigit() and len(text.rsplit(",", 1)[-1]) <= 2):
        return False
    if currency.upper() in ZERO_DECIMAL:
        return False
    return text.lstrip("+-").isdigit()


def to_major(raw: str, currency: str, unit: str) -> Decimal:
    value = parse_amount(raw)
    if amount_is_minor(raw, currency, unit) and currency.upper() not in ZERO_DECIMAL:
        value = value / Decimal("100")
    return quantize(value, currency)


class Payment:
    def __init__(self) -> None:
        self.id = ""
        self.intent = ""
        self.amount = Decimal("0")
        self.refunded = Decimal("0")
        self.currency = ""
        self.created: datetime | None = None
        self.email = ""
        self.order_id = ""
        self.site_url = ""
        self.payment_type = ""
        self.subscription = ""
        self.invoice = ""
        self.captured = True
        self.status = ""
        self.category = ""

    @property
    def open_amount(self) -> Decimal:
        left = self.amount - self.refunded
        if left < 0:
            return Decimal("0")
        return quantize(left, self.currency)

    def ids(self) -> set[str]:
        found = set()
        if self.id:
            found.add(self.id)
        if self.intent:
            found.add(self.intent)
        return found


class Order:
    def __init__(self) -> None:
        self.id = ""
        self.status = ""
        self.email = ""
        self.total = Decimal("0")
        self.currency = ""
        self.created: datetime | None = None
        self.transaction_id = ""
        self.intent_id = ""
        self.captured_flag = ""
        self.method = ""

    def stored_ids(self) -> set[str]:
        found = set()
        if self.transaction_id:
            found.add(self.transaction_id)
        if self.intent_id:
            found.add(self.intent_id)
        return found

    def status_key(self) -> str:
        return (self.status or "").strip().lower()


class Case:
    def __init__(self, kind: str, label: str) -> None:
        self.kind = kind
        self.label = label
        self.email = ""
        self.payments: list[Payment] = []
        self.order_ids: list[str] = []


def load_payments(path: str, opts: argparse.Namespace) -> list[Payment]:
    headers, rows = read_csv(path)
    if not headers:
        return []
    id_col = pick_column(headers, opts.id_column, PAYMENT_ID_NAMES, "payment id", True)
    amount_col = pick_column(headers, opts.amount_column, AMOUNT_NAMES, "amount", True)
    currency_col = pick_column(headers, opts.currency_column, CURRENCY_NAMES, "currency", True)
    created_col = pick_column(headers, opts.created_column, CREATED_NAMES, "created time", True)
    intent_col = pick_column(headers, opts.intent_column, INTENT_NAMES, "intent", False)
    refunded_col = pick_column(headers, opts.refunded_column, REFUNDED_NAMES, "amount refunded", False)
    captured_amt_col = pick_column(
        headers, opts.captured_amount_column, CAPTURED_AMOUNT_NAMES, "amount captured", False
    )
    captured_col = pick_column(headers, opts.captured_column, CAPTURED_NAMES, "captured", False)
    email_col = pick_column(headers, opts.email_column, EMAIL_NAMES, "email", False)
    status_col = pick_column(headers, opts.status_column, STATUS_NAMES, "status", False)
    category_col = pick_column(headers, opts.category_column, CATEGORY_NAMES, "reporting category", False)
    sub_col = pick_column(headers, opts.subscription_column, SUBSCRIPTION_NAMES, "subscription", False)
    inv_col = pick_column(headers, opts.invoice_column, INVOICE_NAMES, "invoice", False)

    refunds_by_charge: dict[str, Decimal] = {}
    payments: list[Payment] = []
    for row in rows:
        category = (row.get(category_col) or "").strip().lower() if category_col else ""
        charge_id = (row.get(id_col) or "").strip() if id_col else ""
        currency = (row.get(currency_col) or "").strip().upper() if currency_col else ""
        if category in ("refund", "payment_refund") and charge_id:
            raw_amt = row.get(amount_col) or "0"
            refunds_by_charge[charge_id] = refunds_by_charge.get(charge_id, Decimal("0")) + abs(
                to_major(raw_amt, currency or "USD", opts.amount_unit)
            )
            continue
        if category and category not in ("charge", "payment", ""):
            continue
        pay = Payment()
        pay.id = charge_id
        pay.intent = (row.get(intent_col) or "").strip() if intent_col else ""
        if not pay.id and pay.intent:
            pay.id = pay.intent
        pay.currency = currency
        raw_amount = row.get(amount_col) or "0"
        if captured_amt_col and (row.get(captured_amt_col) or "").strip():
            raw_amount = row.get(captured_amt_col) or raw_amount
        pay.amount = to_major(raw_amount, pay.currency or "USD", opts.amount_unit)
        if refunded_col and (row.get(refunded_col) or "").strip():
            pay.refunded = to_major(row.get(refunded_col) or "0", pay.currency or "USD", opts.amount_unit)
        pay.created = parse_time(row.get(created_col) or "") if created_col else None
        pay.status = (row.get(status_col) or "").strip().lower() if status_col else ""
        pay.category = category
        captured_flag = truthy(row.get(captured_col) or "") if captured_col else None
        if captured_flag is False:
            pay.captured = False
        elif pay.status in ("failed", "canceled", "cancelled", "requires_capture", "uncaptured"):
            pay.captured = False
        elif captured_amt_col and (row.get(captured_amt_col) or "").strip():
            captured_amt = to_major(row.get(captured_amt_col) or "0", pay.currency or "USD", opts.amount_unit)
            if captured_amt == 0:
                pay.captured = False
        pay.subscription = (row.get(sub_col) or "").strip() if sub_col else ""
        pay.invoice = (row.get(inv_col) or "").strip() if inv_col else ""
        pay.order_id = meta_from_row(row, headers, "order_id", opts.meta_order_id_column)
        pay.site_url = meta_from_row(row, headers, "site_url", opts.meta_site_column).rstrip("/")
        pay.payment_type = meta_from_row(row, headers, "payment_type", opts.meta_type_column).lower()
        email_meta = meta_from_row(row, headers, "customer_email", opts.meta_email_column)
        email_col_val = (row.get(email_col) or "").strip() if email_col else ""
        pay.email = (email_meta or email_col_val).lower()
        payments.append(pay)

    for pay in payments:
        extra = refunds_by_charge.get(pay.id, Decimal("0"))
        if extra and pay.refunded == 0:
            pay.refunded = quantize(extra, pay.currency or "USD")
    return payments


def load_orders(path: str, opts: argparse.Namespace) -> list[Order]:
    headers, rows = read_csv(path)
    if not headers:
        return []
    id_col = pick_column(headers, opts.order_id_column, ORDER_ID_NAMES, "order id", True)
    status_col = pick_column(headers, opts.order_status_column, ORDER_STATUS_NAMES, "order status", True)
    email_col = pick_column(headers, opts.order_email_column, ORDER_EMAIL_NAMES, "billing email", True)
    total_col = pick_column(headers, opts.order_total_column, ORDER_TOTAL_NAMES, "order total", True)
    currency_col = pick_column(headers, opts.order_currency_column, ORDER_CURRENCY_NAMES, "order currency", True)
    date_col = pick_column(headers, opts.order_date_column, ORDER_DATE_NAMES, "order date", False)
    txn_col = pick_column(headers, opts.order_txn_column, ORDER_TXN_NAMES, "transaction id", False)
    intent_col = pick_column(headers, opts.order_intent_column, ORDER_INTENT_NAMES, "intent id", False)
    cap_col = pick_column(headers, opts.order_captured_column, ORDER_CAPTURED_NAMES, "charge captured", False)
    method_col = pick_column(headers, opts.order_method_column, ORDER_METHOD_NAMES, "payment method", False)
    orders: list[Order] = []
    for row in rows:
        order = Order()
        order.id = (row.get(id_col) or "").strip() if id_col else ""
        order.status = (row.get(status_col) or "").strip() if status_col else ""
        order.email = ((row.get(email_col) or "").strip() if email_col else "").lower()
        order.currency = ((row.get(currency_col) or "").strip() if currency_col else "").upper()
        raw_total = row.get(total_col) or "0" if total_col else "0"
        order.total = to_major(raw_total, order.currency or "USD", "major")
        order.created = parse_time(row.get(date_col) or "") if date_col else None
        order.transaction_id = (row.get(txn_col) or "").strip() if txn_col else ""
        order.intent_id = (row.get(intent_col) or "").strip() if intent_col else ""
        order.captured_flag = (row.get(cap_col) or "").strip() if cap_col else ""
        order.method = (row.get(method_col) or "").strip() if method_col else ""
        orders.append(order)
    return orders


def same_shop(a: Payment, b: Payment, site_url: str | None) -> bool:
    if site_url:
        want = site_url.rstrip("/")
        if a.site_url and a.site_url != want:
            return False
        if b.site_url and b.site_url != want:
            return False
    if a.site_url and b.site_url and a.site_url != b.site_url:
        return False
    return True


def is_renewal(pay: Payment) -> bool:
    if pay.payment_type == "recurring":
        return True
    if pay.subscription:
        return True
    return False


def captured_open(pay: Payment) -> bool:
    return pay.captured and pay.open_amount > 0 and not is_renewal(pay)


def order_by_id(orders: list[Order], order_id: str) -> Order | None:
    for order in orders:
        if order.id == order_id:
            return order
    return None


def orders_for_payment(pay: Payment, orders: list[Order]) -> list[Order]:
    found: list[Order] = []
    ids = pay.ids()
    for order in orders:
        if pay.order_id and order.id == pay.order_id:
            found.append(order)
            continue
        if ids & order.stored_ids():
            found.append(order)
    return found


def format_time(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def find_cases(
    payments: list[Payment],
    orders: list[Order],
    window: timedelta,
    site_url: str | None,
) -> list[Case]:
    live = [p for p in payments if captured_open(p)]
    if site_url:
        want = site_url.rstrip("/")
        live = [p for p in live if not p.site_url or p.site_url == want]
        payments = [p for p in payments if not p.site_url or p.site_url == want]

    cases: list[Case] = []
    used: set[str] = set()

    by_order: dict[str, list[Payment]] = {}
    for pay in live:
        if pay.order_id:
            by_order.setdefault(pay.order_id, []).append(pay)

    for order_id, group in by_order.items():
        group = [p for p in group if captured_open(p)]
        if len(group) < 2:
            continue
        group.sort(key=lambda p: p.created or datetime.min.replace(tzinfo=timezone.utc))
        shop_order = order_by_id(orders, order_id)
        stored = shop_order.stored_ids() if shop_order else set()
        known = [p for p in group if p.ids() & stored]
        unknown = [p for p in group if not (p.ids() & stored)]
        if shop_order and stored and not unknown:
            continue
        case = Case("B", "B")
        case.email = group[0].email or (shop_order.email if shop_order else "")
        case.payments = group
        case.order_ids = [order_id]
        cases.append(case)
        for pay in group:
            used.add(pay.id)

    for pay in live:
        if pay.id in used:
            continue
        matched = orders_for_payment(pay, orders)
        weak = False
        order_ids: list[str] = []
        if not matched:
            if pay.order_id:
                weak = True
                order_ids = [pay.order_id]
            else:
                continue
        else:
            for order in matched:
                order_ids.append(order.id)
                if order.status_key() in WEAK_STATUSES:
                    weak = True
        if not weak:
            continue
        case = Case("C", "C")
        case.email = pay.email
        case.payments = [pay]
        case.order_ids = order_ids
        cases.append(case)
        used.add(pay.id)

    remaining = [p for p in live if p.id not in used]
    remaining.sort(key=lambda p: p.created or datetime.min.replace(tzinfo=timezone.utc))
    paired: set[str] = set()
    for i, first in enumerate(remaining):
        if first.id in paired or not first.email or first.created is None:
            continue
        partners = [first]
        for second in remaining[i + 1 :]:
            if second.id in paired or second.created is None:
                continue
            if second.email != first.email:
                continue
            if second.currency != first.currency:
                continue
            if second.amount != first.amount:
                continue
            if not same_shop(first, second, site_url):
                continue
            if second.created - first.created > window:
                break
            partners.append(second)
        if len(partners) < 2:
            continue
        paid_orders = []
        for pay in partners:
            for order in orders_for_payment(pay, orders):
                if order.status_key() in PAID_STATUSES and order.id not in paid_orders:
                    paid_orders.append(order.id)
            if pay.order_id:
                order = order_by_id(orders, pay.order_id)
                if order and order.status_key() in PAID_STATUSES and order.id not in paid_orders:
                    paid_orders.append(order.id)
        if len(paid_orders) < 2 and len({p.order_id for p in partners if p.order_id}) < 2:
            continue
        case = Case("A", "A look at this")
        case.email = first.email
        case.payments = partners
        case.order_ids = paid_orders or [p.order_id for p in partners if p.order_id]
        cases.append(case)
        for pay in partners:
            paired.add(pay.id)
            used.add(pay.id)

    return cases


def extra_open(case: Case) -> Decimal:
    if not case.payments:
        return Decimal("0")
    currency = case.payments[0].currency
    if case.kind == "C":
        return case.payments[0].open_amount
    opens = [p.open_amount for p in case.payments]
    if not opens:
        return Decimal("0")
    kept = max(opens)
    extra = sum(opens, Decimal("0")) - kept
    return quantize(extra, currency)


def render(cases: list[Case]) -> str:
    lines: list[str] = []
    sums: dict[str, Decimal] = {}
    for case in cases:
        lines.append(case.label)
        if case.email:
            lines.append("  customer %s" % case.email)
        if case.order_ids:
            lines.append("  orders %s" % " ".join(case.order_ids))
        for pay in case.payments:
            lines.append(
                "  payment %s %s %s %s refunded %s open %s"
                % (
                    pay.id,
                    format_money(pay.amount, pay.currency),
                    pay.currency,
                    format_time(pay.created),
                    format_money(pay.refunded, pay.currency),
                    format_money(pay.open_amount, pay.currency),
                )
            )
        extra = extra_open(case)
        currency = case.payments[0].currency if case.payments else ""
        if currency:
            sums[currency] = sums.get(currency, Decimal("0")) + extra
            lines.append("  still open extra %s %s" % (format_money(extra, currency), currency))
    lines.append("cases: %d" % len(cases))
    lines.append("A look at this: %d" % sum(1 for c in cases if c.kind == "A"))
    lines.append("B: %d" % sum(1 for c in cases if c.kind == "B"))
    lines.append("C: %d" % sum(1 for c in cases if c.kind == "C"))
    if sums:
        for currency in sorted(sums):
            lines.append("sum still open extra: %s %s" % (format_money(sums[currency], currency), currency))
    else:
        lines.append("sum still open extra: 0")
    lines.append("plugin was not run")
    lines.append("do not refund before looking at both payments at Stripe")
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Find WooCommerce Stripe payments that may have charged a customer twice."
    )
    parser.add_argument("payments", nargs="?", default=SAMPLE_PAYMENTS)
    parser.add_argument("orders", nargs="?", default=SAMPLE_ORDERS)
    parser.add_argument("--window-minutes", type=int, default=30)
    parser.add_argument("--site-url", default=None)
    parser.add_argument("--amount-unit", choices=("auto", "major", "minor"), default="auto")
    parser.add_argument("--id-column")
    parser.add_argument("--intent-column")
    parser.add_argument("--amount-column")
    parser.add_argument("--refunded-column")
    parser.add_argument("--captured-amount-column")
    parser.add_argument("--currency-column")
    parser.add_argument("--created-column")
    parser.add_argument("--captured-column")
    parser.add_argument("--email-column")
    parser.add_argument("--status-column")
    parser.add_argument("--category-column")
    parser.add_argument("--subscription-column")
    parser.add_argument("--invoice-column")
    parser.add_argument("--meta-order-id-column")
    parser.add_argument("--meta-site-column")
    parser.add_argument("--meta-email-column")
    parser.add_argument("--meta-type-column")
    parser.add_argument("--order-id-column")
    parser.add_argument("--order-status-column")
    parser.add_argument("--order-email-column")
    parser.add_argument("--order-total-column")
    parser.add_argument("--order-currency-column")
    parser.add_argument("--order-date-column")
    parser.add_argument("--order-txn-column")
    parser.add_argument("--order-intent-column")
    parser.add_argument("--order-captured-column")
    parser.add_argument("--order-method-column")
    return parser


def run(payments_path: str, orders_path: str, opts: argparse.Namespace) -> str:
    payments = load_payments(payments_path, opts)
    orders = load_orders(orders_path, opts)
    window = timedelta(minutes=opts.window_minutes)
    cases = find_cases(payments, orders, window, opts.site_url)
    return render(cases)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    opts = parser.parse_args(argv)
    sys.stdout.write(run(opts.payments, opts.orders, opts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
