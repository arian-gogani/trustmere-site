# Who made this refund?

An owner reads this in two minutes: Stripe can name a Dashboard user, or a key, or a connected app. It cannot name the person behind a key. A burst, a missing customer request, a first refund, or a night-time refund is marked **look at this**. That is not proof.

The demo here is invented data. It is not a copy of any real Stripe account. What Stripe lets you prove, and what it does not, is in `SOURCES.md`.

Leave out customer names, emails, card numbers and whole keys.

```
python3 -I who_refunded.py refunds.json events.json --logs logs.json --keys keys.json --out out
python3 -I who_refunded.py --demo --out demo_out
python3 -I test_who_refunded.py
```

`refunds.json` and `events.json` are what Stripe's API or CLI writes. Request logs are not in the API: copy them from Workbench if you still have them. `keys.json` says whether a key ending is `agent`, `program`, or `shared`. A key shared by an agent and a website ends as **can not be told**, with the advice to give each its own key.

If you want the refunds and events fetched for you:

```
export STRIPE_READ_KEY=rk_live_...
python3 -I fetch.py --i-am-reading-my-own-stripe --out stripe_json
```

Without that extra word the fetch script does nothing. A full secret key (`sk_`) is refused. The fetch has not been run against a live Stripe account.

MIT. Latebind.
