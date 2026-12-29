#!/usr/bin/env python3
"""Invented-account tests for who_refunded.py. python3 -I test_who_refunded.py"""

from __future__ import annotations

import csv
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import fetch
import who_refunded

ATHENS = ZoneInfo("Europe/Athens")
FULL_KEY = "rk_live_invented_neverprint9k2m"
EMAIL = "buyer.invented@example.test"


def ts(hour: int, minute: int = 0, day: int = 10) -> int:
    return int(datetime(2026, 12, day, hour, minute, tzinfo=ATHENS).timestamp())


def refund(rid: str, created: int, amount: int = 10000, reason=None, metadata=None, application=None, extra=None):
    row = {
        "id": rid,
        "object": "refund",
        "amount": amount,
        "currency": "eur",
        "created": created,
        "reason": reason,
        "metadata": metadata or {},
        "status": "succeeded",
        "charge": "ch_" + rid[3:],
        "customer": "cus_should_not_appear",
        "receipt_email": EMAIL,
        "destination_details": {"card": {"last4": "4242"}},
    }
    if application is not None:
        row["application"] = application
    if extra:
        row.update(extra)
    return row


def event(rid: str, created: int, req: str | None, obj=None):
    return {
        "id": "evt_" + rid,
        "object": "event",
        "type": "refund.created",
        "created": created,
        "request": {"id": req, "idempotency_key": None},
        "data": {"object": obj or {"id": rid, "object": "refund"}},
    }


def api_log(req: str, rid: str, created: int, key: str, ip: str = "203.0.113.10", kind: str = ""):
    row = {
        "id": req,
        "created": created,
        "method": "POST",
        "path": "/v1/refunds",
        "source": "API",
        "ip": ip,
        "user_agent": "Stripe/v1 PythonBindings/10.0.0",
        "api_key": key,
        "response": {"id": rid, "object": "refund"},
    }
    if kind:
        row["key_kind"] = kind
    return row


def dash_log(req: str, rid: str, created: int, user: str = "Maria Owner"):
    return {
        "id": req,
        "created": created,
        "method": "POST",
        "path": "/v1/refunds",
        "source": "Dashboard",
        "user": user,
        "ip": "203.0.113.10",
        "response": {"id": rid, "object": "refund"},
    }


def write_json(folder: str, name: str, payload) -> str:
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle)
    return path


def read_findings(folder: str) -> list[dict]:
    with open(os.path.join(folder, "findings.csv"), encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def read_text(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def run_case(folder, refunds, events, logs=None, keys=None, approvals=None, settings=None):
    rpath = write_json(folder, "refunds.json", {"object": "list", "data": refunds})
    epath = write_json(folder, "events.json", {"object": "list", "data": events})
    args = [rpath, epath, "--out", os.path.join(folder, "out")]
    if logs is not None:
        args += ["--logs", write_json(folder, "logs.json", {"data": logs})]
    if keys is not None:
        args += ["--keys", write_json(folder, "keys.json", {"keys": keys})]
    if approvals is not None:
        args += ["--approvals", write_json(folder, "approvals.json", {"data": approvals})]
    if settings is not None:
        args += ["--settings", write_json(folder, "settings.json", settings)]
    code = who_refunded.main(args)
    return code, os.path.join(folder, "out")


SETTINGS = {
    "timezone": "Europe/Athens",
    "work_start_hour": 9,
    "work_end_hour": 18,
    "usual_ips": ["203.0.113.10"],
    "burst_count": 5,
    "burst_window_seconds": 600,
}


class WhoRefundedTests(unittest.TestCase):
    def test_greek_case_thirty_refunds(self):
        demo = who_refunded.greek_demo()
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "out")
            result = who_refunded.run(
                demo["refunds"],
                demo["events"],
                demo["logs"],
                demo["keys"],
                None,
                demo["settings"],
                out,
                "greek",
            )
            self.assertEqual(result["n"], 30)
            self.assertEqual(result["total_cents"], 300000)
            rows = read_findings(out)
            self.assertEqual(len(rows), 30)
            for row in rows:
                self.assertEqual(row["who"], "program with key ending in 9k2m")
                self.assertTrue(row["look_at_this"])
                self.assertIn("came in a burst", row["look_at_this"])
                self.assertIn("no customer request noted", row["look_at_this"])
                self.assertIn("outside working hours", row["look_at_this"])
            self.assertIn("first refund by that key in this file", rows[0]["look_at_this"])
            page = read_text(os.path.join(out, "report.html"))
            csv_text = read_text(os.path.join(out, "findings.csv"))
            for blob in (page, csv_text):
                self.assertNotIn(FULL_KEY, blob)
                self.assertNotIn("rk_live_invented_agent9k2m", blob)
                self.assertNotIn(EMAIL, blob)
                self.assertNotIn("4242", blob)
            self.assertIn("not proof", page.lower())
            self.assertIn("Who made these refunds?", page)

    def test_person_refunds_thirty_by_hand(self):
        refunds, events, logs = [], [], []
        for i in range(30):
            rid = "re_hand_%02d" % (i + 1)
            req = "req_hand_%02d" % (i + 1)
            created = ts(10, i)
            obj = refund(rid, created, reason="requested_by_customer")
            refunds.append(obj)
            events.append(event(rid, created, req, obj))
            logs.append(dash_log(req, rid, created))
        with tempfile.TemporaryDirectory() as tmp:
            code, out = run_case(tmp, refunds, events, logs, settings=SETTINGS)
            self.assertEqual(code, 0)
            rows = read_findings(out)
            self.assertEqual(len(rows), 30)
            for row in rows:
                self.assertEqual(row["who"], "person in the Dashboard")
                self.assertIn("Maria Owner", row["note"])
                self.assertNotIn("no customer request noted", row["look_at_this"])

    def test_returns_program(self):
        refunds, events, logs = [], [], []
        key = "rk_live_invented_returns7ab1"
        for i in range(8):
            rid = "re_ret_%02d" % (i + 1)
            req = "req_ret_%02d" % (i + 1)
            created = ts(11, i * 5)
            obj = refund(
                rid,
                created,
                reason="requested_by_customer",
                metadata={"customer_request": "return-%d" % (i + 1)},
            )
            refunds.append(obj)
            events.append(event(rid, created, req, obj))
            logs.append(api_log(req, rid, created, key))
        keys = [{"ending": "7ab1", "kind": "program", "name": "returns desk"}]
        with tempfile.TemporaryDirectory() as tmp:
            code, out = run_case(tmp, refunds, events, logs, keys, settings=SETTINGS)
            self.assertEqual(code, 0)
            rows = read_findings(out)
            self.assertEqual(len(rows), 8)
            for row in rows:
                self.assertEqual(row["who"], "program with key ending in 7ab1")
                self.assertNotIn("no customer request noted", row["look_at_this"])
                self.assertNotIn("outside working hours", row["look_at_this"])
                self.assertNotIn("came in a burst", row["look_at_this"])

    def test_stolen_key_from_another_country(self):
        refunds, events, logs = [], [], []
        key = "rk_live_invented_stolen55xz"
        for i in range(6):
            rid = "re_stl_%02d" % (i + 1)
            req = "req_stl_%02d" % (i + 1)
            created = ts(3, i)
            obj = refund(rid, created)
            refunds.append(obj)
            events.append(event(rid, created, req, obj))
            logs.append(api_log(req, rid, created, key, ip="198.51.100.77"))
        with tempfile.TemporaryDirectory() as tmp:
            code, out = run_case(tmp, refunds, events, logs, settings=SETTINGS)
            self.assertEqual(code, 0)
            rows = read_findings(out)
            for row in rows:
                self.assertEqual(row["who"], "program with key ending in 55xz")
                self.assertIn("request IP is not one of the usual addresses", row["look_at_this"])
                self.assertIn("outside working hours", row["look_at_this"])
                self.assertNotIn("proof", row["look_at_this"].lower())

    def test_mix(self):
        r1 = refund("re_mix_1", ts(10), reason="requested_by_customer")
        r2 = refund("re_mix_2", ts(11))
        r3 = refund("re_mix_3", ts(12), application="ca_invented_app")
        r4 = refund("re_mix_4", ts(13))
        r5 = refund("re_mix_5", ts(14), reason="expired_uncaptured_charge")
        events = [
            event("re_mix_1", ts(10), "req_mix_1", r1),
            event("re_mix_2", ts(11), "req_mix_2", r2),
            event("re_mix_3", ts(12), "req_mix_3", r3),
            event("re_mix_4", ts(13), "req_mix_4", r4),
            event("re_mix_5", ts(14), None, r5),
        ]
        logs = [
            dash_log("req_mix_1", "re_mix_1", ts(10)),
            api_log("req_mix_2", "re_mix_2", ts(11), "rk_live_invented_shop22aa", kind="agent"),
        ]
        approvals = [{"refund": "re_mix_2", "status": "approved"}]
        keys = [{"ending": "22aa", "kind": "agent"}]
        with tempfile.TemporaryDirectory() as tmp:
            code, out = run_case(
                tmp, [r1, r2, r3, r4, r5], events, logs, keys, approvals, SETTINGS
            )
            self.assertEqual(code, 0)
            by_id = {row["refund_id"]: row for row in read_findings(out)}
            self.assertEqual(by_id["re_mix_1"]["who"], "person in the Dashboard")
            self.assertEqual(by_id["re_mix_2"]["who"], "agent key with approval")
            self.assertEqual(by_id["re_mix_3"]["who"], "connected app")
            self.assertEqual(by_id["re_mix_4"]["who"], "can not be told")
            self.assertEqual(by_id["re_mix_5"]["who"], "can not be told")

    def test_agent_key_without_approval(self):
        obj = refund("re_ag_1", ts(15))
        events = [event("re_ag_1", ts(15), "req_ag_1", obj)]
        logs = [api_log("req_ag_1", "re_ag_1", ts(15), "rk_live_invented_agent88bb", kind="agent")]
        keys = [{"ending": "88bb", "kind": "agent"}]
        with tempfile.TemporaryDirectory() as tmp:
            code, out = run_case(tmp, [obj], events, logs, keys, approvals=[], settings=SETTINGS)
            self.assertEqual(code, 0)
            row = read_findings(out)[0]
            self.assertEqual(row["who"], "agent key without")

    def test_shared_key_can_not_be_told(self):
        refunds, events, logs = [], [], []
        key = "rk_live_invented_shared44cc"
        for i, ua_ip in enumerate((("website", "203.0.113.10"), ("agent", "203.0.113.40"))):
            rid = "re_sh_%d" % (i + 1)
            req = "req_sh_%d" % (i + 1)
            created = ts(16, i)
            obj = refund(rid, created)
            refunds.append(obj)
            events.append(event(rid, created, req, obj))
            log = api_log(req, rid, created, key, ip=ua_ip[1])
            log["user_agent"] = ua_ip[0]
            logs.append(log)
        keys = [{"ending": "44cc", "kind": "shared", "name": "agent and website"}]
        with tempfile.TemporaryDirectory() as tmp:
            code, out = run_case(tmp, refunds, events, logs, keys, settings=SETTINGS)
            self.assertEqual(code, 0)
            rows = read_findings(out)
            page = read_text(os.path.join(out, "report.html"))
            for row in rows:
                self.assertEqual(row["who"], "can not be told")
                self.assertIn("Give each its own key", row["note"])
            self.assertIn("Give each its own key", page)

    def test_full_key_never_printed(self):
        obj = refund("re_key_1", ts(10), extra={"metadata": {"note": FULL_KEY, "mail": EMAIL}})
        events = [event("re_key_1", ts(10), "req_key_1", obj)]
        logs = [api_log("req_key_1", "re_key_1", ts(10), FULL_KEY)]
        with tempfile.TemporaryDirectory() as tmp:
            code, out = run_case(tmp, [obj], events, logs, settings=SETTINGS)
            self.assertEqual(code, 0)
            blob = read_text(os.path.join(out, "findings.csv")) + read_text(
                os.path.join(out, "report.html")
            )
            self.assertNotIn(FULL_KEY, blob)
            self.assertNotIn(EMAIL, blob)
            self.assertNotIn("cus_should_not_appear", blob)
            self.assertIn("9k2m", blob)

    def test_look_at_this_is_never_called_proof(self):
        demo = who_refunded.greek_demo()
        result = who_refunded.analyse(
            demo["refunds"], demo["events"], demo["logs"], demo["keys"], None, demo["settings"]
        )
        for row in result["rows"]:
            self.assertNotIn("proof", (row["look_at_this"] or "").lower())
            self.assertNotIn("proof", (row["note"] or "").lower())

    def test_fetch_does_nothing_without_extra_word(self):
        err = io.StringIO()
        old = sys.stderr
        sys.stderr = err
        try:
            code = fetch.main([])
        finally:
            sys.stderr = old
        self.assertEqual(code, 2)
        self.assertIn("Nothing done", err.getvalue())

    def test_fetch_refuses_full_secret_key(self):
        err = io.StringIO()
        old = sys.stderr
        sys.stderr = err
        try:
            code = fetch.main(
                ["--i-am-reading-my-own-stripe"],
                env={"STRIPE_READ_KEY": "sk_live_invented_fullkey_xxxx"},
            )
        finally:
            sys.stderr = old
        self.assertEqual(code, 2)
        self.assertIn("full secret key", err.getvalue())
        self.assertNotIn("sk_live_invented_fullkey_xxxx", err.getvalue())

    def test_fetch_refuses_key_on_command_line(self):
        err = io.StringIO()
        old = sys.stderr
        sys.stderr = err
        try:
            code = fetch.main(["--i-am-reading-my-own-stripe", "--key", "rk_live_abcd"])
        finally:
            sys.stderr = old
        self.assertEqual(code, 2)
        self.assertIn("command line", err.getvalue())

    def test_cli_demo(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "demo")
            code = who_refunded.main(["--demo", "--out", out])
            self.assertEqual(code, 0)
            self.assertTrue(os.path.isfile(os.path.join(out, "report.html")))
            self.assertTrue(os.path.isfile(os.path.join(out, "findings.csv")))


if __name__ == "__main__":
    unittest.main()
