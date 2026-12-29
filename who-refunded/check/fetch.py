#!/usr/bin/env python3
"""Read refunds and events from Stripe. Standard library. GET only.

Request logs are not in Stripe's API. Copy those from the Dashboard.

  export STRIPE_READ_KEY=rk_live_...
  python3 -I fetch.py --i-am-reading-my-own-stripe --out stripe_json

Does nothing without the extra word. Refuses a full secret key (sk_).
Refuses a key written on the command line. Writes no customer names,
emails or card data. Not yet run against a live Stripe account.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from who_refunded import drop_private  # noqa: E402

API = "https://api.stripe.com"
HELP = (
    "Make a restricted key: Developers, API keys, Create secret key.\n"
    "Give it Read on Refunds and Events. Everything else: None.\n"
    "export STRIPE_READ_KEY=rk_live_...\n"
    "This script only sends GET. It cannot create a refund.\n"
)


class Stop(Exception):
    pass


def check_key(key: str) -> str:
    key = key or ""
    if not key:
        return "STRIPE_READ_KEY is not set.\n" + HELP
    if key.startswith("sk_"):
        return "This is a full secret key (sk_). It is refused and was not sent anywhere.\n" + HELP
    if key.startswith("pk_"):
        return "This is a publishable key (pk_). It cannot read refunds.\n" + HELP
    if not key.startswith(("rk_live_", "rk_test_")):
        return "This does not look like a restricted Stripe key. It was not sent anywhere.\n" + HELP
    if key != key.strip() or any(ch.isspace() for ch in key):
        return "The key has a space or line break in it.\n" + HELP
    return ""


def http_get(path: str, params: list[tuple[str, str]], key: str, opener=None, wait=time.sleep) -> dict:
    if not path.startswith("/v1/") or "://" in path or ".." in path:
        raise Stop("refused to ask for %r" % path)
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    token = base64.b64encode((key + ":").encode("ascii")).decode("ascii")
    opener = opener or urllib.request.urlopen
    for attempt in range(5):
        request = urllib.request.Request(url, method="GET")
        request.add_header("Authorization", "Basic " + token)
        try:
            with opener(request, timeout=60) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            code = error.code
            if code in (429, 500, 502, 503, 504) and attempt < 4:
                wait(2 ** attempt)
                continue
            if code == 401:
                raise Stop("Stripe did not accept the key (401).\n" + HELP)
            if code == 403:
                raise Stop("The key may not read %s (403). Set Refunds and Events to Read.\n" % path)
            raise Stop("Stripe answered %d for %s.\n" % (code, path))
    raise Stop("Stripe kept answering busy for %s.\n" % path)


def list_all(fetch, path: str, extra: list[tuple[str, str]]) -> list:
    rows = []
    after = ""
    while True:
        params = [("limit", "100")] + extra
        if after:
            params.append(("starting_after", after))
        page = fetch(path, params)
        data = page.get("data") or []
        rows.extend(data)
        if not page.get("has_more") or not data:
            break
        after = data[-1].get("id") or ""
        if not after:
            break
    return rows


def write_json(path: str, payload: dict) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(drop_private(payload), handle, indent=2)
        handle.write("\n")


def main(argv: list[str] | None = None, opener=None, env=None) -> int:
    parser = argparse.ArgumentParser(description="Read refunds and events. GET only.")
    parser.add_argument(
        "--i-am-reading-my-own-stripe",
        action="store_true",
        dest="go",
        help="required extra word; without it the script does nothing",
    )
    parser.add_argument("--out", default="stripe_json")
    parser.add_argument("--key", default="", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.key:
        print("A key on the command line is refused. Use STRIPE_READ_KEY.", file=sys.stderr)
        return 2
    if not args.go:
        print(
            "Nothing done. Add --i-am-reading-my-own-stripe when you mean to read your own Stripe account.",
            file=sys.stderr,
        )
        return 2

    env = env if env is not None else os.environ
    key = env.get("STRIPE_READ_KEY") or ""
    why = check_key(key)
    if why:
        print(why, file=sys.stderr)
        return 2

    def fetch(path, params):
        return http_get(path, params, key, opener=opener)

    try:
        refunds = list_all(fetch, "/v1/refunds", [])
        created = list_all(fetch, "/v1/events", [("type", "refund.created")])
        charged = list_all(fetch, "/v1/events", [("type", "charge.refunded")])
    except Stop as err:
        print(str(err), file=sys.stderr)
        return 1

    os.makedirs(args.out, exist_ok=True)
    write_json(os.path.join(args.out, "refunds.json"), {"object": "list", "data": refunds})
    write_json(
        os.path.join(args.out, "events.json"),
        {"object": "list", "data": created + charged},
    )
    print(
        "Wrote %s/refunds.json (%d) and %s/events.json (%d). Request logs are not in the API: copy them from the Dashboard."
        % (args.out, len(refunds), args.out, len(created) + len(charged))
    )
    print("Key used ends in %s." % key[-4:])
    return 0


if __name__ == "__main__":
    sys.exit(main())
