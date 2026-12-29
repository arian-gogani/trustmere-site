#!/usr/bin/env python3
"""Who made this refund? Offline, read only, standard library.

Reads refunds and events as Stripe's API or CLI writes them (JSON), plus
request logs, key notes, and approval events if the owner copied them out
of the Dashboard. Writes findings.csv and report.html on this computer.
Nothing is sent. Whole keys are never printed. Customer names, emails and
card data are left out.

  python3 -I who_refunded.py refunds.json events.json --out out
  python3 -I who_refunded.py refunds.json events.json --logs logs.json --keys keys.json --approvals approvals.json --out out
  python3 -I who_refunded.py --demo --out demo_out
  python3 -I test_who_refunded.py
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))

WHO_PERSON = "person in the Dashboard"
WHO_PROGRAM = "program with key ending in"
WHO_AGENT_OK = "agent key with approval"
WHO_AGENT_NO = "agent key without"
WHO_APP = "connected app"
WHO_UNKNOWN = "can not be told"

LOOK = "look at this"
SHARED_ADVICE = "Give each its own key: one for the agent, one for the website."

KEY_RE = re.compile(
    r"\b(?:sk|rk)_(?:live|test|org_live|org_test)_[A-Za-z0-9]+",
    re.I,
)
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
CARD_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")
DROP_KEYS = {
    "customer",
    "customer_account",
    "customer_email",
    "receipt_email",
    "billing_details",
    "shipping",
    "destination_details",
    "payment_method_details",
    "payment_method",
    "email",
    "name",
    "phone",
    "address",
    "card",
    "last4",
    "fingerprint",
    "cvc_check",
}

CSV_HEADER = [
    "refund_id",
    "when",
    "amount",
    "currency",
    "who",
    "key_ending",
    "look_at_this",
    "note",
]


def key_ending(value: Any) -> str:
    """Last four characters of a key, never the rest."""
    if value is None:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    found = KEY_RE.search(text)
    if found:
        text = found.group(0)
    text = text.replace("...", "").replace("…", "")
    if text.lower().startswith("ending "):
        text = text[7:].strip()
    cleaned = re.sub(r"[^A-Za-z0-9]", "", text)
    if len(cleaned) <= 4:
        return cleaned
    return cleaned[-4:]


def redact_text(text: str) -> str:
    text = KEY_RE.sub(lambda m: "key ending in " + key_ending(m.group(0)), text)
    text = EMAIL_RE.sub("[email left out]", text)
    text = CARD_RE.sub("[card data left out]", text)
    return text


def drop_private(obj: Any) -> Any:
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k in DROP_KEYS:
                continue
            out[k] = drop_private(v)
        return out
    if isinstance(obj, list):
        return [drop_private(x) for x in obj]
    if isinstance(obj, str):
        return redact_text(obj)
    return obj


def load_json(path: str) -> Any:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def as_list(payload: Any) -> list:
    if payload is None:
        return []
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        if isinstance(payload.get("data"), list):
            return payload["data"]
        if isinstance(payload.get("refunds"), list):
            return payload["refunds"]
        if isinstance(payload.get("events"), list):
            return payload["events"]
        if isinstance(payload.get("logs"), list):
            return payload["logs"]
        if isinstance(payload.get("keys"), list):
            return payload["keys"]
        if isinstance(payload.get("approvals"), list):
            return payload["approvals"]
    return []


def unix(value: Any) -> int:
    if value is None or value == "":
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip()
    if text.isdigit():
        return int(text)
    try:
        return int(datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return 0


def money(amount: Any, currency: str) -> str:
    try:
        cents = int(amount)
    except (TypeError, ValueError):
        return str(amount)
    cur = (currency or "").upper() or "?"
    whole = cents / 100
    if cur in ("EUR", "USD", "GBP"):
        sign = {"EUR": "EUR ", "USD": "USD ", "GBP": "GBP "}[cur]
        return "%s%.2f" % (sign, whole)
    return "%s %.2f" % (cur, whole)


def when_text(ts: int, tz: ZoneInfo) -> str:
    if not ts:
        return ""
    return datetime.fromtimestamp(ts, tz).strftime("%Y-%m-%d %H:%M")


def refunds_from(payload: Any) -> list[dict]:
    rows = []
    for item in as_list(payload):
        if not isinstance(item, dict):
            continue
        if item.get("object") == "refund" or str(item.get("id", "")).startswith("re_"):
            rows.append(drop_private(item))
    return rows


def refund_ids_in_event(event: dict) -> list[str]:
    ids = []
    data = event.get("data") or {}
    obj = data.get("object") if isinstance(data, dict) else None
    if not isinstance(obj, dict):
        return ids
    if obj.get("object") == "refund" or str(obj.get("id", "")).startswith("re_"):
        ids.append(obj["id"])
    refunds = obj.get("refunds")
    if isinstance(refunds, dict):
        for r in refunds.get("data") or []:
            if isinstance(r, dict) and r.get("id"):
                ids.append(r["id"])
    elif isinstance(refunds, list):
        for r in refunds:
            if isinstance(r, dict) and r.get("id"):
                ids.append(r["id"])
            elif isinstance(r, str):
                ids.append(r)
    return ids


def events_by_refund(payload: Any) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for event in as_list(payload):
        if not isinstance(event, dict):
            continue
        event = drop_private(event)
        kind = event.get("type") or ""
        if kind not in ("refund.created", "charge.refunded", "refund.updated"):
            if not refund_ids_in_event(event):
                continue
        for rid in refund_ids_in_event(event):
            prev = found.get(rid)
            if prev is None or kind == "refund.created":
                found[rid] = event
    return found


def log_request_id(log: dict) -> str:
    for key in ("id", "request_id", "request"):
        val = log.get(key)
        if isinstance(val, str) and val.startswith("req_"):
            return val
        if isinstance(val, dict) and isinstance(val.get("id"), str):
            return val["id"]
    return str(log.get("id") or "")


def log_refund_id(log: dict) -> str:
    for key in ("refund", "refund_id", "response_id"):
        val = log.get(key)
        if isinstance(val, str) and val.startswith("re_"):
            return val
    for nest in ("response", "response_body", "body"):
        body = log.get(nest)
        if isinstance(body, str):
            try:
                body = json.loads(body)
            except json.JSONDecodeError:
                body = None
        if isinstance(body, dict):
            if str(body.get("id", "")).startswith("re_"):
                return body["id"]
            data = body.get("data")
            if isinstance(data, dict) and str(data.get("id", "")).startswith("re_"):
                return data["id"]
    path = str(log.get("path") or log.get("url") or "")
    m = re.search(r"/v1/refunds/(re_[A-Za-z0-9]+)", path)
    if m:
        return m.group(1)
    return ""


def log_source(log: dict) -> str:
    src = str(log.get("source") or log.get("Source") or "").strip()
    return src


def log_user(log: dict) -> str:
    for key in ("user", "User", "dashboard_user", "user_email"):
        val = log.get(key)
        if isinstance(val, str) and val.strip() and "@" not in val:
            return redact_text(val.strip())
        if isinstance(val, dict):
            name = val.get("name") or val.get("id") or ""
            if name and "@" not in str(name):
                return redact_text(str(name))
    return ""


def log_ip(log: dict) -> str:
    for key in ("ip", "request_ip", "ip_address", "IP"):
        val = log.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def log_ua(log: dict) -> str:
    for key in ("user_agent", "userAgent", "source_user_agent"):
        val = log.get(key)
        if isinstance(val, str) and val.strip() and val.strip() not in ("API", "Dashboard"):
            return redact_text(val.strip())
    return ""


def log_key_raw(log: dict) -> str:
    for key in ("api_key", "key", "apiKey", "secret_key"):
        val = log.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, dict):
            for inner in ("id", "name", "ending", "last4", "key"):
                if val.get(inner):
                    return str(val[inner])
    if log.get("key_ending"):
        return str(log["key_ending"])
    return ""


def log_key_kind(log: dict) -> str:
    for key in ("key_kind", "kind", "key_type"):
        val = str(log.get(key) or "").strip().lower()
        if val in ("agent", "program", "shared", "website"):
            return "program" if val == "website" else val
    if log.get("agent") is True or log.get("agent_tagged") is True:
        return "agent"
    return ""


def index_logs(payload: Any) -> tuple[dict[str, dict], dict[str, dict]]:
    by_req: dict[str, dict] = {}
    by_refund: dict[str, dict] = {}
    for item in as_list(payload):
        if not isinstance(item, dict):
            continue
        log = drop_private(item)
        rid = log_request_id(log)
        if rid:
            by_req[rid] = log
        refund_id = log_refund_id(log)
        if refund_id:
            by_refund[refund_id] = log
    return by_req, by_refund


def index_keys(payload: Any) -> dict[str, dict]:
    found = {}
    for item in as_list(payload):
        if not isinstance(item, dict):
            continue
        ending = key_ending(item.get("ending") or item.get("key_ending") or item.get("key") or "")
        if not ending:
            continue
        kind = str(item.get("kind") or item.get("key_kind") or "").strip().lower()
        if kind == "website":
            kind = "program"
        found[ending] = {
            "ending": ending,
            "kind": kind,
            "name": redact_text(str(item.get("name") or "")),
        }
    return found


def index_approvals(payload: Any) -> list[dict]:
    rows = []
    for item in as_list(payload):
        if isinstance(item, dict):
            rows.append(drop_private(item))
    return rows


def approval_for(refund_id: str, request_id: str, approvals: list[dict]) -> str:
    """Return 'approved', 'denied', or ''."""
    for row in approvals:
        ids = {
            str(row.get("refund") or ""),
            str(row.get("refund_id") or ""),
            str(row.get("target") or ""),
            str(row.get("request") or ""),
            str(row.get("request_id") or ""),
        }
        if refund_id not in ids and (not request_id or request_id not in ids):
            action = row.get("action") if isinstance(row.get("action"), dict) else {}
            if refund_id not in {
                str(action.get("refund") or ""),
                str(action.get("id") or ""),
            } and request_id not in {str(action.get("request_id") or "")}:
                continue
        status = str(row.get("status") or row.get("decision") or "").lower()
        kind = str(row.get("type") or row.get("event") or "").lower()
        if status in ("approved", "succeeded") or "approved" in kind or kind.endswith(".succeeded"):
            return "approved"
        if status in ("denied", "rejected") or "denied" in kind or "rejected" in kind:
            return "denied"
        if status in ("created", "pending"):
            return "pending"
    return ""


def find_log(refund_id: str, event: dict | None, by_req: dict, by_refund: dict) -> dict | None:
    if refund_id in by_refund:
        return by_refund[refund_id]
    req = ""
    if event:
        request = event.get("request")
        if isinstance(request, dict):
            req = request.get("id") or ""
        elif isinstance(request, str):
            req = request
    if req and req in by_req:
        return by_req[req]
    return None


def customer_request_noted(refund: dict) -> bool:
    if str(refund.get("reason") or "") == "requested_by_customer":
        return True
    meta = refund.get("metadata") or {}
    if not isinstance(meta, dict):
        return False
    for key, val in meta.items():
        blob = ("%s %s" % (key, val)).lower()
        if "customer" in blob and ("request" in blob or "asked" in blob or "return" in blob):
            return True
        if str(key).lower() in ("customer_request", "requested_by_customer", "return_id"):
            return True
    return False


def classify(
    refund: dict,
    event: dict | None,
    log: dict | None,
    keys: dict[str, dict],
    approvals: list[dict],
) -> tuple[str, str, str]:
    """Return (who, key_ending, note)."""
    refund_id = str(refund.get("id") or "")
    ending = ""
    note = ""
    request_id = ""
    if event:
        request = event.get("request")
        if isinstance(request, dict):
            request_id = str(request.get("id") or "")
        elif isinstance(request, str):
            request_id = request

    application = refund.get("application")
    if isinstance(application, dict):
        application = application.get("id") or application.get("name") or "app"
    if application:
        return WHO_APP, "", "Connect application %s created this refund." % redact_text(str(application))

    if log is None:
        if request_id:
            return (
                WHO_UNKNOWN,
                "",
                "The event names request %s, but no request log was given. Request logs are in the Dashboard, not in the API."
                % request_id,
            )
        reason = str(refund.get("reason") or "")
        if reason == "expired_uncaptured_charge":
            return (
                WHO_UNKNOWN,
                "",
                "Stripe itself made this refund (expired uncaptured charge). No person and no key.",
            )
        if event and not request_id:
            return (
                WHO_UNKNOWN,
                "",
                "The event has an empty request id. Stripe says that means the event was automatic. A Dashboard refund can still have a request log: copy that log if you can.",
            )
        return WHO_UNKNOWN, "", "No request log and no event for this refund."

    source = log_source(log)
    user = log_user(log)
    raw_key = log_key_raw(log)
    ending = key_ending(raw_key)
    kind = log_key_kind(log)
    if ending and ending in keys and keys[ending].get("kind"):
        kind = keys[ending]["kind"] or kind

    if kind == "shared":
        return WHO_UNKNOWN, ending, SHARED_ADVICE

    if source.lower() == "dashboard" or (user and not ending):
        who_user = user or "a team member"
        return WHO_PERSON, "", "Dashboard user: %s." % who_user

    if kind == "agent" or (ending and keys.get(ending, {}).get("kind") == "agent"):
        decision = approval_for(refund_id, request_id, approvals)
        if decision == "approved":
            return WHO_AGENT_OK, ending, "Agent key ending in %s. A reviewer approved this refund." % ending
        return (
            WHO_AGENT_NO,
            ending,
            "Agent key ending in %s. No approval event was found for this refund." % ending,
        )

    if ending:
        return (
            "%s %s" % (WHO_PROGRAM, ending),
            ending,
            "Stripe names the key, not the person or program that used it.",
        )

    if source.lower() == "api":
        return WHO_UNKNOWN, "", "The request log shows an API call but no key ending."

    return WHO_UNKNOWN, ending, "The request log does not name a Dashboard user or a key."


def look_flags(
    rows: list[dict],
    settings: dict,
    tz: ZoneInfo,
) -> None:
    burst_n = int(settings.get("burst_count") or 5)
    burst_window = int(settings.get("burst_window_seconds") or 600)
    start_h = int(settings.get("work_start_hour") or 9)
    end_h = int(settings.get("work_end_hour") or 18)
    usual_ips = set(settings.get("usual_ips") or [])

    by_actor: dict[str, list[dict]] = defaultdict(list)
    first_seen: dict[str, str] = {}
    ordered = sorted(rows, key=lambda r: r["_ts"])
    for row in ordered:
        actor = row["key_ending"] or row["who"]
        by_actor[actor].append(row)
        if row["key_ending"] and row["key_ending"] not in first_seen:
            first_seen[row["key_ending"]] = row["refund_id"]

    burst_ids = set()
    for actor, group in by_actor.items():
        times = [r["_ts"] for r in group]
        for i, t in enumerate(times):
            n = sum(1 for u in times if 0 <= u - t <= burst_window)
            if n >= burst_n:
                for r in group:
                    if 0 <= r["_ts"] - t <= burst_window or 0 <= t - r["_ts"] <= burst_window:
                        burst_ids.add(r["refund_id"])

    for row in rows:
        flags = []
        if row["refund_id"] in burst_ids:
            flags.append("came in a burst")
        if not row["_customer_request"]:
            flags.append("no customer request noted")
        if row["key_ending"] and first_seen.get(row["key_ending"]) == row["refund_id"]:
            flags.append("first refund by that key in this file")
        if row["_ts"]:
            local = datetime.fromtimestamp(row["_ts"], tz)
            if local.hour < start_h or local.hour >= end_h or local.weekday() >= 5:
                flags.append("outside working hours")
        ip = row.get("_ip") or ""
        if ip and usual_ips and ip not in usual_ips:
            flags.append("request IP is not one of the usual addresses")
        row["look_at_this"] = "; ".join(flags)


def analyse(
    refunds_payload: Any,
    events_payload: Any,
    logs_payload: Any = None,
    keys_payload: Any = None,
    approvals_payload: Any = None,
    settings: dict | None = None,
) -> dict:
    settings = dict(settings or {})
    tz_name = settings.get("timezone") or "UTC"
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("UTC")
        tz_name = "UTC"

    refunds = refunds_from(refunds_payload)
    events = events_by_refund(events_payload)
    by_req, by_refund = index_logs(logs_payload)
    keys = index_keys(keys_payload)
    approvals = index_approvals(approvals_payload)

    rows = []
    for refund in refunds:
        rid = str(refund.get("id") or "")
        event = events.get(rid)
        log = find_log(rid, event, by_req, by_refund)
        who, ending, note = classify(refund, event, log, keys, approvals)
        ts = unix(refund.get("created"))
        row = {
            "refund_id": rid,
            "when": when_text(ts, tz),
            "amount": money(refund.get("amount"), str(refund.get("currency") or "")),
            "amount_cents": int(refund.get("amount") or 0),
            "currency": str(refund.get("currency") or ""),
            "who": who,
            "key_ending": ending,
            "look_at_this": "",
            "note": note,
            "_ts": ts,
            "_customer_request": customer_request_noted(refund),
            "_ip": log_ip(log) if log else "",
            "_ua": log_ua(log) if log else "",
        }
        rows.append(row)

    look_flags(rows, settings, tz)
    rows.sort(key=lambda r: (r["_ts"], r["refund_id"]))

    counts: dict[str, int] = defaultdict(int)
    look_n = 0
    total = 0
    for row in rows:
        counts[row["who"]] += 1
        if row["look_at_this"]:
            look_n += 1
        total += row["amount_cents"]

    shared = any(SHARED_ADVICE in (r["note"] or "") for r in rows)
    return {
        "rows": rows,
        "counts": dict(counts),
        "look_n": look_n,
        "total_cents": total,
        "currency": rows[0]["currency"] if rows else "",
        "timezone": tz_name,
        "shared": shared,
        "n": len(rows),
    }


def write_csv(path: str, rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_HEADER, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: redact_text(str(row.get(k) or "")) for k in CSV_HEADER})


def write_html(path: str, result: dict, title: str) -> None:
    counts = result["counts"]
    order_prefix = [
        WHO_PERSON,
        WHO_PROGRAM,
        WHO_AGENT_OK,
        WHO_AGENT_NO,
        WHO_APP,
        WHO_UNKNOWN,
    ]
    bits = []
    used = set()
    for prefix in order_prefix:
        for name, n in counts.items():
            if name == prefix or name.startswith(prefix + " "):
                bits.append("<li><strong>%d</strong> %s</li>" % (n, html.escape(name)))
                used.add(name)
    for name, n in counts.items():
        if name not in used:
            bits.append("<li><strong>%d</strong> %s</li>" % (n, html.escape(name)))

    look_rows = [r for r in result["rows"] if r["look_at_this"]]
    look_html = []
    for r in look_rows[:40]:
        look_html.append(
            "<li><code>%s</code> %s, %s. %s. <em>%s</em></li>"
            % (
                html.escape(r["refund_id"]),
                html.escape(r["amount"]),
                html.escape(r["when"]),
                html.escape(r["who"]),
                html.escape(LOOK + ": " + r["look_at_this"]),
            )
        )

    table = []
    for r in result["rows"]:
        table.append(
            "<tr><td><code>%s</code></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>"
            % (
                html.escape(r["refund_id"]),
                html.escape(r["when"]),
                html.escape(r["amount"]),
                html.escape(r["who"]),
                html.escape((LOOK + ": " + r["look_at_this"]) if r["look_at_this"] else ""),
                html.escape(r["note"]),
            )
        )

    shared = ""
    if result["shared"]:
        shared = "<p class='warn'>%s</p>" % html.escape(SHARED_ADVICE)

    total = money(result["total_cents"], result["currency"])
    page = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%(title)s</title>
<style>
body { font: 18px/1.45 Georgia, serif; max-width: 920px; margin: 32px auto; padding: 0 20px; color: #1a1a1a; overflow-wrap: anywhere; }
h1 { font-size: 28px; margin-bottom: 8px; }
h2 { font-size: 20px; margin-top: 28px; }
.lead { font-size: 20px; }
.muted { color: #444; }
.warn { background: #fff4d6; padding: 12px 14px; }
table { border-collapse: collapse; width: 100%%; font-size: 15px; }
th, td { border-bottom: 1px solid #ddd; text-align: left; padding: 6px 8px; vertical-align: top; }
th { font-size: 13px; }
code { font-size: 13px; }
@media (max-width: 640px) {
  body { font-size: 16px; margin: 16px auto; padding: 0 16px; }
  h1 { font-size: 22px; }
  table, thead, tbody, tr, th, td { display: block; width: 100%%; }
  thead { display: none; }
  tr { border-bottom: 1px solid #ddd; padding: 8px 0; }
  td { border: 0; padding: 2px 0; }
}
</style>
</head>
<body>
<h1>Who made these refunds?</h1>
<p class="lead">%(n)d refunds, %(total)s. Times in %(tz)s.</p>
<p>This page uses what Stripe already recorded. It names a person only when a Dashboard request log names that person. It names a key only by its last four characters. It never names the human behind a shared key.</p>
%(shared)s
<h2>Who Stripe can name</h2>
<ul>
%(counts)s
</ul>
<p class="muted">"Can not be told" means the files do not name a person, a key, or a connected app. It is not a finding of guilt.</p>
<h2>Look at this</h2>
<p>These marks are for a first look. They are not proof of who made the refund.</p>
<ul>
%(looks)s
</ul>
<h2>Each refund</h2>
<table>
<thead><tr><th>Refund</th><th>When</th><th>Amount</th><th>Who</th><th>Look at this</th><th>Note</th></tr></thead>
<tbody>
%(table)s
</tbody>
</table>
<p class="muted">Customer names, emails and card data are left out. Whole keys are never printed. What Stripe can and cannot prove is in SOURCES.md.</p>
</body>
</html>
""" % {
        "title": html.escape(title),
        "n": result["n"],
        "total": html.escape(total),
        "tz": html.escape(result["timezone"]),
        "shared": shared,
        "counts": "\n".join(bits) or "<li>No refunds in the file.</li>",
        "looks": "\n".join(look_html) or "<li>Nothing marked for a first look.</li>",
        "table": "\n".join(table),
    }
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(page)


def greek_demo() -> dict[str, Any]:
    """Invented reconstruction of the published Greek seminar case.

    30 refunds of 100 euros. The key was given to an agent and was not
    marked as an agent key in Stripe, so Stripe can only name the key.
    """
    tz = ZoneInfo("Europe/Athens")
    start = int(datetime(2026, 12, 10, 21, 4, tzinfo=tz).timestamp())
    refunds = []
    events = []
    logs = []
    for i in range(30):
        n = i + 1
        rid = "re_greek_%02d" % n
        req = "req_greek_%02d" % n
        ts = start + i * 18
        refunds.append(
            {
                "id": rid,
                "object": "refund",
                "amount": 10000,
                "currency": "eur",
                "created": ts,
                "reason": None,
                "metadata": {},
                "status": "succeeded",
                "charge": "ch_greek_%02d" % n,
            }
        )
        events.append(
            {
                "id": "evt_greek_%02d" % n,
                "object": "event",
                "type": "refund.created",
                "created": ts,
                "request": {"id": req, "idempotency_key": None},
                "data": {"object": refunds[-1]},
            }
        )
        logs.append(
            {
                "id": req,
                "created": ts,
                "method": "POST",
                "path": "/v1/refunds",
                "source": "API",
                "ip": "203.0.113.40",
                "user_agent": "Stripe/v1 PythonBindings/10.0.0",
                "api_key": "rk_live_invented_agent9k2m",
                "response": {"id": rid, "object": "refund"},
            }
        )
    return {
        "refunds": {"object": "list", "data": refunds},
        "events": {"object": "list", "data": events},
        "logs": {"data": logs},
        "keys": {
            "keys": [
                {
                    "ending": "9k2m",
                    "kind": "program",
                    "name": "key the seminar office gave its software",
                }
            ]
        },
        "settings": {
            "timezone": "Europe/Athens",
            "work_start_hour": 9,
            "work_end_hour": 18,
            "usual_ips": ["203.0.113.40"],
            "burst_count": 5,
            "burst_window_seconds": 600,
        },
    }


def run(refunds, events, logs, keys, approvals, settings, out_dir, title) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    result = analyse(refunds, events, logs, keys, approvals, settings)
    write_csv(os.path.join(out_dir, "findings.csv"), result["rows"])
    write_html(os.path.join(out_dir, "report.html"), result, title)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Who made this refund? Offline, read only.")
    parser.add_argument("refunds", nargs="?", help="refunds JSON from Stripe API or CLI")
    parser.add_argument("events", nargs="?", help="events JSON from Stripe API or CLI")
    parser.add_argument("--logs", help="request logs copied from the Dashboard")
    parser.add_argument("--keys", help="which key endings are agent, program, or shared")
    parser.add_argument("--approvals", help="approval events copied from Security history")
    parser.add_argument("--settings", help="timezone, working hours, usual IPs")
    parser.add_argument("--out", default="out", help="folder for findings.csv and report.html")
    parser.add_argument("--demo", action="store_true", help="run the invented Greek case")
    args = parser.parse_args(argv)

    if args.demo:
        demo = greek_demo()
        result = run(
            demo["refunds"],
            demo["events"],
            demo["logs"],
            demo["keys"],
            None,
            demo["settings"],
            args.out,
            "Who made these refunds? Invented Greek seminar case",
        )
        print("Wrote %s/findings.csv and %s/report.html (%d refunds)." % (args.out, args.out, result["n"]))
        return 0

    if not args.refunds or not args.events:
        parser.print_help()
        return 2

    settings = {}
    if args.settings:
        loaded = load_json(args.settings)
        if isinstance(loaded, dict):
            settings = loaded
    result = run(
        load_json(args.refunds),
        load_json(args.events),
        load_json(args.logs) if args.logs else None,
        load_json(args.keys) if args.keys else None,
        load_json(args.approvals) if args.approvals else None,
        settings,
        args.out,
        "Who made these refunds?",
    )
    print("Wrote %s/findings.csv and %s/report.html (%d refunds)." % (args.out, args.out, result["n"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
