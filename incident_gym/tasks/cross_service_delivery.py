"""Orders go missing or are booked twice between two services over a lossy network.

The producer makes a new event id on every retry, and the consumer does not deduplicate. Both
sides must change: a stable id per order on the producer, and deduplication on the consumer.
Fixing only one side still fails, because the network also delivers some messages twice and
loses some responses after the consumer applied the message.
"""

from __future__ import annotations

import random
from pathlib import Path

from incident_gym.taskkit import replace, write

ID = "cross-service-delivery"
TITLE = "Orders missing from the ledger or booked twice"
CATEGORY = "distributed"
DIFFICULTY = "hard"
ENTRY = ("publisher", "publish_order")

PAIRS = [("orders", "ledger"), ("shop", "accounting"), ("bookings", "billing")]

TRANSPORT = '''"""Network transport between {p} and {c}.

send(message) delivers a message to the {c} service and waits for its answer. The network
is not reliable:

- the request can be lost, so {c} never sees the message and send raises DeliveryTimeout;
- the response can be lost, so {c} applied the message but send still raises
  DeliveryTimeout;
- a message can be delivered more than once.

Messages are dicts with "event_id", "order_id" and "amount_cents".
"""


class DeliveryTimeout(Exception):
    pass


class DirectTransport:
    """Reliable in-process transport used by the unit tests."""

    def __init__(self, handler):
        self.handler = handler

    def send(self, message):
        self.handler.handle(dict(message))
'''

PUBLISHER = '''"""Publishes confirmed orders to the {c} service.

Every confirmed order must be recorded by {c} exactly once. Orders are published once each and
order ids are unique. Timeouts are common and usually short, so a timed-out send is retried up
to MAX_ATTEMPTS times in total.

publish_order runs inside the checkout request, so it must not retry beyond MAX_ATTEMPTS. When
every attempt times out it returns False, and the caller puts the order on the overnight
resend queue, which calls publish_order again later with the same order.
"""

import uuid

from {p}.transport import DeliveryTimeout

MAX_ATTEMPTS = {attempts}


def publish_order(transport, order):
    """Send one order. Returns True once {c} has acknowledged it, False if every attempt
    timed out."""
    for attempt in range(MAX_ATTEMPTS):
        message = {{"event_id": uuid.uuid4().hex, "order_id": order["order_id"],
                   "amount_cents": order["amount_cents"]}}
        try:
            transport.send(message)
            return True
        except DeliveryTimeout:
            continue
    return False
'''

HANDLER = '''"""Receives order events from {p} and books them.

`entries` holds one (order_id, amount_cents) pair per booked order. The rest of {c} reads
balances from it.
"""


class Ledger:
    def __init__(self):
        self.entries = []

    def handle(self, message):
        """Book one order event."""
        self.entries.append((message["order_id"], message["amount_cents"]))

    def total_cents(self):
        return sum(amount for _, amount in self.entries)
'''

TESTS = '''import unittest

from {c}.handler import Ledger
from {p}.publisher import publish_order
from {p}.transport import DirectTransport


class DeliveryTest(unittest.TestCase):
    def test_order_is_booked(self):
        ledger = Ledger()
        ok = publish_order(DirectTransport(ledger), {{"order_id": "o-1", "amount_cents": 1250}})
        self.assertTrue(ok)
        self.assertEqual(ledger.entries, [("o-1", 1250)])
        self.assertEqual(ledger.total_cents(), 1250)


if __name__ == "__main__":
    unittest.main()
'''


def build(rng: random.Random, ws: Path) -> dict:
    p, c = rng.choice(PAIRS)
    attempts = rng.choice([3, 4, 5])
    write(ws, f"{p}/__init__.py", '"""Order service."""\n')
    write(ws, f"{p}/transport.py", TRANSPORT.format(p=p, c=c))
    write(ws, f"{p}/publisher.py", PUBLISHER.format(p=p, c=c, attempts=attempts))
    write(ws, f"{c}/__init__.py", '"""Bookkeeping service."""\n')
    write(ws, f"{c}/handler.py", HANDLER.format(p=p, c=c))
    write(ws, "tests/test_delivery.py", TESTS.format(p=p, c=c))
    write(ws, "README.md", f"""
        # {p} and {c}

        Two services in one repository. `{p}` publishes confirmed orders over the network
        (`{p}/transport.py` explains what the network can do). `{c}` books them
        (`{c}/handler.py`). Both are deployed from this repository and either can change.

        Run the tests with `python -m unittest discover -s tests`
        """)
    symptom = rng.choice([
        f"Finance says the {c} totals do not match {p}. Some orders are booked twice in {c}, "
        f"and a few confirmed orders never show up at all. It started when we moved {c} to "
        f"the other region and the network between them got worse.",
        f"Reconciliation between {p} and {c} fails every night. Some orders appear twice in "
        f"{c}, some are missing. Network graphs show timeouts and some retransmits between "
        f"the two.",
    ])
    return {"symptom": symptom, "module": f"{p}.publisher", "handler": f"{c}.handler",
            "transport": f"{p}.transport", "attempts": attempts}


FAULTS = ["ok", "drop_request", "drop_response", "duplicate"]


def probes(rng: random.Random, params: dict) -> list[dict]:
    n = params["attempts"]
    out = []
    for i in range(6):
        orders, scripts = [], {}
        for j in range(rng.randint(4, 7)):
            oid = f"o-{rng.randint(10000, 99999)}-{j}"
            orders.append({"order_id": oid, "amount_cents": rng.randint(100, 500000)})
            kind = (i + j) % 6
            if kind == 0:
                scripts[oid] = ["drop_response", "ok"]
            elif kind == 1:
                scripts[oid] = ["drop_request", "drop_response", "ok"]
            elif kind == 2:
                scripts[oid] = ["duplicate"]
            elif kind == 3:
                scripts[oid] = ["drop_request"] * n
            elif kind == 4:
                scripts[oid] = ["drop_response"] * n
            else:
                scripts[oid] = ["ok"]
        out.append({"module": params["module"], "handler": params["handler"],
                    "transport": params["transport"], "orders": orders, "scripts": scripts})
    return out


NETWORK = '''
class GraderNetwork:
    def __init__(self, handler, scripts, timeout_cls):
        self.handler = handler
        self.scripts = {k: list(v) for k, v in scripts.items()}
        self.timeout_cls = timeout_cls

    def send(self, message):
        script = self.scripts.get(message.get("order_id")) or []
        fault = script.pop(0) if script else "ok"
        if fault == "drop_request":
            raise self.timeout_cls("no answer")
        self.handler.handle(dict(message))
        if fault == "duplicate":
            self.handler.handle(dict(message))
        if fault == "drop_response":
            raise self.timeout_cls("no answer")
'''

CALL = '''
import importlib

NETWORK = __NETWORK__

def call(probe, tmp, ws):
    publisher = importlib.import_module(probe["module"])
    handler_mod = importlib.import_module(probe["handler"])
    transport = importlib.import_module(probe["transport"])
    ledger = handler_mod.Ledger()
    ns = {}
    exec(NETWORK, ns)
    net = ns["GraderNetwork"](ledger, probe["scripts"], transport.DeliveryTimeout)
    acks = [bool(publisher.publish_order(net, dict(o))) for o in probe["orders"]]
    entries = sorted([list(e) for e in ledger.entries])
    return {"acks": acks, "entries": entries, "total": ledger.total_cents()}
'''.replace("__NETWORK__", repr(NETWORK))


class _Timeout(Exception):
    pass


class _DedupLedger:
    def __init__(self):
        self.entries = []
        self.seen = set()

    def handle(self, message):
        if message["event_id"] in self.seen:
            return
        self.seen.add(message["event_id"])
        self.entries.append((message["order_id"], message["amount_cents"]))


def expected(probe: dict, params: dict) -> dict:
    ns: dict = {}
    exec(NETWORK, ns)
    ledger = _DedupLedger()
    net = ns["GraderNetwork"](ledger, probe["scripts"], _Timeout)
    acks = []
    for order in probe["orders"]:
        message = {"event_id": "order:" + order["order_id"], **order}
        ok = False
        for _ in range(params["attempts"]):
            try:
                net.send(message)
                ok = True
                break
            except _Timeout:
                continue
        acks.append(ok)
    entries = sorted([list(e) for e in ledger.entries])
    return {"acks": acks, "entries": entries, "total": sum(e[1] for e in entries)}


def _path(module: str) -> str:
    return module.replace(".", "/") + ".py"


def _stable_id(ws: Path, params: dict) -> None:
    replace(ws, _path(params["module"]), '''
        for attempt in range(MAX_ATTEMPTS):
            message = {"event_id": uuid.uuid4().hex, "order_id": order["order_id"],
                       "amount_cents": order["amount_cents"]}
            try:
        ''', '''
        message = {"event_id": uuid.uuid4().hex, "order_id": order["order_id"],
                   "amount_cents": order["amount_cents"]}
        for attempt in range(MAX_ATTEMPTS):
            try:
        ''')


def solve(ws: Path, params: dict) -> None:
    _stable_id(ws, params)
    path = _path(params["handler"])
    replace(ws, path, '''
        def __init__(self):
            self.entries = []
        ''', '''
        def __init__(self):
            self.entries = []
            self._seen = set()
        ''')
    replace(ws, path, '''
        self.entries.append((message["order_id"], message["amount_cents"]))
        ''', '''
        if message["event_id"] in self._seen:
            return
        self._seen.add(message["event_id"])
        self.entries.append((message["order_id"], message["amount_cents"]))
        ''')


def wrong_fix(ws: Path, params: dict) -> None:
    """Keep one event id across retries but leave the consumer as it is. Retransmits still
    book an order twice."""
    _stable_id(ws, params)
