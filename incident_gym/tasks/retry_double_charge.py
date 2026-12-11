"""A retry after a gateway timeout charges the customer a second time."""

from __future__ import annotations

import random
from pathlib import Path

from incident_gym.taskkit import replace, write

ID = "retry-double-charge"
TITLE = "Customers are charged twice after a slow payment"
CATEGORY = "concurrency"
DIFFICULTY = "medium"
ENTRY = ("client", "charge")

PACKAGES = ["payments", "checkout", "billingclient"]

# The gateway the grader uses. The same source runs in the probe child (with the project's own
# exception classes) and in the parent (with local ones) to compute the expected outcome.
GATEWAY = '''
class GraderGateway:
    def __init__(self, scripts, timeout_cls, declined_cls):
        self.scripts = {k: list(v) for k, v in scripts.items()}
        self.timeout_cls = timeout_cls
        self.declined_cls = declined_cls
        self.ledger = []
        self.by_key = {}
        self.counter = 0

    def create_charge(self, amount_cents, reference, idempotency_key=None):
        if idempotency_key is not None and idempotency_key in self.by_key:
            return dict(self.by_key[idempotency_key])
        script = self.scripts.get(reference) or ["ok"]
        step = script.pop(0) if script else "ok"
        if step == "timeout_before":
            raise self.timeout_cls("gateway did not answer")
        if step == "declined":
            raise self.declined_cls("card declined")
        self.counter += 1
        receipt = {"charge_id": f"ch_{self.counter}", "amount_cents": amount_cents,
                   "reference": reference}
        self.ledger.append([reference, amount_cents])
        if idempotency_key is not None:
            self.by_key[idempotency_key] = receipt
        if step == "timeout_after":
            raise self.timeout_cls("gateway did not answer")
        return dict(receipt)
'''


def build(rng: random.Random, ws: Path) -> dict:
    pkg = rng.choice(PACKAGES)
    attempts = rng.choice([3, 4])
    write(ws, f"{pkg}/__init__.py", '"""Payment client."""\n')
    write(ws, f"{pkg}/errors.py", '''
        class GatewayTimeout(Exception):
            """The gateway did not answer in time. The charge may or may not have gone through."""


        class CardDeclined(Exception):
            """The card was declined. Never retried."""
        ''')
    write(ws, f"{pkg}/gateway.py", '''
        """In-memory gateway used by the tests. The real one has the same interface.

        create_charge(amount_cents, reference, idempotency_key=None) -> receipt dict

        If idempotency_key was seen before, the gateway returns the original receipt and does
        not charge again. It can raise GatewayTimeout before or after the charge is recorded,
        and CardDeclined.
        """

        from itertools import count


        class FakeGateway:
            def __init__(self):
                self.charges = []
                self._ids = count(1)
                self._by_key = {}

            def create_charge(self, amount_cents, reference, idempotency_key=None):
                if idempotency_key is not None and idempotency_key in self._by_key:
                    return dict(self._by_key[idempotency_key])
                receipt = {"charge_id": f"ch_{next(self._ids)}", "amount_cents": amount_cents,
                           "reference": reference}
                self.charges.append(receipt)
                if idempotency_key is not None:
                    self._by_key[idempotency_key] = receipt
                return dict(receipt)
        ''')
    write(ws, f"{pkg}/client.py", f'''
        """Charges an order through the payment gateway.

        A charge is retried when the gateway times out, up to MAX_ATTEMPTS attempts in total,
        because timeouts are usually transient. CardDeclined is final and is never retried.
        An order must never be charged more than once.
        """

        from {pkg}.errors import CardDeclined, GatewayTimeout

        MAX_ATTEMPTS = {attempts}


        def charge(gateway, order_id, amount_cents):
            """Charge an order. Returns the gateway's receipt for it."""
            last_error = None
            for attempt in range(MAX_ATTEMPTS):
                try:
                    return gateway.create_charge(amount_cents=amount_cents, reference=order_id)
                except GatewayTimeout as exc:
                    last_error = exc
            raise last_error
        ''')
    write(ws, "tests/test_client.py", f'''
        import unittest

        from {pkg}.client import charge
        from {pkg}.gateway import FakeGateway


        class ChargeTest(unittest.TestCase):
            def test_simple_charge(self):
                gateway = FakeGateway()
                receipt = charge(gateway, "order-1", 4999)
                self.assertEqual(receipt["amount_cents"], 4999)
                self.assertEqual(len(gateway.charges), 1)


        if __name__ == "__main__":
            unittest.main()
        ''')
    write(ws, "README.md", f"""
        # {pkg}

        Client for our payment gateway. Read the docstrings in `client.py` and `gateway.py`
        for the contract. The gateway supports idempotency keys.

        Run the tests with `python -m unittest discover -s tests`
        """)
    symptom = rng.choice([
        "Support has a handful of customers charged twice for one order, all on days when the "
        "payment gateway was slow. The gateway's dashboard shows two separate successful "
        "charges with the same order reference.",
        "Duplicate charges again. Every case lines up with gateway timeouts in our logs. We "
        "cannot just stop retrying: most timeouts are blips and the retry is what saves the "
        "sale.",
    ])
    return {"symptom": symptom, "module": f"{pkg}.client", "errors": f"{pkg}.errors",
            "attempts": attempts}


STEPS = ["ok", "timeout_after", "timeout_before", "declined"]


def probes(rng: random.Random, params: dict) -> list[dict]:
    out = []
    n = params["attempts"]
    for i in range(6):
        orders, scripts = [], {}
        amount = rng.randint(100, 99999)
        for j in range(rng.randint(2, 4)):
            oid = f"ord-{rng.randint(1000, 9999)}-{j}"
            orders.append([oid, amount if j < 2 else rng.randint(100, 99999)])
            kind = (i + j) % 5
            if kind == 0:
                scripts[oid] = ["timeout_after", "ok"]
            elif kind == 1:
                scripts[oid] = ["timeout_before", "timeout_after", "ok"]
            elif kind == 2:
                scripts[oid] = ["timeout_after"] * (n + 1)
            elif kind == 3:
                scripts[oid] = ["declined", "ok"]
            else:
                scripts[oid] = ["ok"]
        out.append({"module": params["module"], "errors": params["errors"], "orders": orders,
                    "scripts": scripts})
    return out


CALL = '''
import importlib

GATEWAY = __GATEWAY__

def call(probe, tmp, ws):
    errors = importlib.import_module(probe["errors"])
    client = importlib.import_module(probe["module"])
    ns = {}
    exec(GATEWAY, ns)
    gateway = ns["GraderGateway"](probe["scripts"], errors.GatewayTimeout, errors.CardDeclined)
    results = []
    for order_id, amount in probe["orders"]:
        try:
            receipt = client.charge(gateway, order_id, amount)
            results.append(receipt.get("charge_id"))
        except Exception as exc:
            results.append("raised:" + type(exc).__name__)
    return {"results": results, "ledger": gateway.ledger}
'''.replace("__GATEWAY__", repr(GATEWAY))


class _Timeout(Exception):
    pass


class _Declined(Exception):
    pass


def expected(probe: dict, params: dict) -> dict:
    ns: dict = {}
    exec(GATEWAY, ns)
    gateway = ns["GraderGateway"](probe["scripts"], _Timeout, _Declined)
    results = []
    for order_id, amount in probe["orders"]:
        outcome = None
        for _ in range(params["attempts"]):
            try:
                outcome = gateway.create_charge(amount, order_id, f"charge:{order_id}")["charge_id"]
                break
            except _Timeout:
                outcome = "raised:GatewayTimeout"
            except _Declined:
                outcome = "raised:CardDeclined"
                break
        results.append(outcome)
    return {"results": results, "ledger": gateway.ledger}


def _file(params: dict) -> str:
    return params["module"].replace(".", "/") + ".py"


def solve(ws: Path, params: dict) -> None:
    replace(ws, _file(params), '''
            last_error = None
            for attempt in range(MAX_ATTEMPTS):
                try:
                    return gateway.create_charge(amount_cents=amount_cents, reference=order_id)
        ''', '''
            last_error = None
            key = f"charge:{order_id}"
            for attempt in range(MAX_ATTEMPTS):
                try:
                    return gateway.create_charge(amount_cents=amount_cents, reference=order_id,
                                                 idempotency_key=key)
        ''')


def wrong_fix(ws: Path, params: dict) -> None:
    """Stop retrying. No more double charges, but every transient timeout now loses the sale."""
    replace(ws, _file(params), f"MAX_ATTEMPTS = {params['attempts']}", "MAX_ATTEMPTS = 1")
