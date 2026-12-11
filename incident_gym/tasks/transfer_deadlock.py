"""Transfers lock the source account, then the destination, so opposite transfers deadlock.

Two threads moving money A to B and B to A each hold one lock and wait for the other. The
obvious fixes each miss something: one global lock stops the deadlock but serialises the whole
settlement run, which the README rules out; a re-entrant lock per account fixes transfers from
an account to itself but not opposite transfers. The fix that holds takes the two locks in one
global order and treats a transfer to the same account as a no-op.
"""

from __future__ import annotations

import random
from pathlib import Path

from incident_gym.taskkit import replace, write

ID = "transfer-deadlock"
TITLE = "Nightly settlement hangs"
CATEGORY = "concurrency"
DIFFICULTY = "expert"
ENTRY = ("bank", "Bank")

PACKAGES = ["ledger", "settle", "payouts"]

BANK = r'''"""Account balances and transfers.

The settlement job runs many threads at once against one Bank. Rules:

- transfer(src, dst, amount) moves a positive whole amount from src to dst and returns True,
  or returns False and changes nothing if src does not have enough. Balances never go
  negative and money is never created or lost.
- Batch files sometimes contain a transfer from an account to itself. It changes nothing and
  returns True.
- Transfers that share no account must be able to run at the same time. Settlement runs 16
  threads; with one big lock it took most of a night, which is why each account has its own
  lock.
- lock_factory and store are passed in by tests and by the settlement job's instrumentation;
  always take locks from self.locks and read and write balances through self.store.
"""

import threading


class DictStore:
    def __init__(self, balances):
        self._balances = dict(balances)

    def get(self, account):
        return self._balances[account]

    def set(self, account, value):
        self._balances[account] = value


class Bank:
    def __init__(self, balances, lock_factory=threading.Lock, store=None):
        self.store = store if store is not None else DictStore(balances)
        self.locks = {account: lock_factory() for account in balances}

    def balance(self, account):
        return self.store.get(account)

    def transfer(self, src, dst, amount):
        with self.locks[src]:
            with self.locks[dst]:
                if self.store.get(src) < amount:
                    return False
                self.store.set(src, self.store.get(src) - amount)
                self.store.set(dst, self.store.get(dst) + amount)
                return True
'''

TESTS = r'''import unittest

from PKG.bank import Bank


class BankTest(unittest.TestCase):
    def test_transfer(self):
        bank = Bank({"A": 100, "B": 5})
        self.assertTrue(bank.transfer("A", "B", 30))
        self.assertEqual((bank.balance("A"), bank.balance("B")), (70, 35))

    def test_not_enough(self):
        bank = Bank({"A": 10, "B": 0})
        self.assertFalse(bank.transfer("A", "B", 11))
        self.assertEqual((bank.balance("A"), bank.balance("B")), (10, 0))


if __name__ == "__main__":
    unittest.main()
'''


def build(rng: random.Random, ws: Path) -> dict:
    pkg = rng.choice(PACKAGES)
    write(ws, f"{pkg}/__init__.py", '"""Settlement ledger."""\n')
    write(ws, f"{pkg}/bank.py", BANK)
    write(ws, "tests/test_bank.py", TESTS.replace("PKG", pkg))
    write(ws, "README.md", f"""
        # {pkg}

        Holds merchant balances and runs the nightly settlement, which replays the day's
        transfer batch on 16 threads against one `Bank`. The rules are in the docstring of
        `{pkg}/bank.py`.

        Run the tests with `python -m unittest discover -s tests`
        """)
    symptom = rng.choice([
        "Nightly settlement hung again at about 40% and had to be killed. A thread dump showed "
        "two threads each waiting on an account lock. It does not happen every night.",
        "Settlement got stuck twice this week. The dump shows threads blocked inside transfer. "
        "One of the stuck batches also had a few transfers where the source and destination "
        "were the same merchant.",
    ])
    return {"symptom": symptom, "module": f"{pkg}.bank"}


def _accounts(rng: random.Random, n: int) -> list[str]:
    nums = rng.sample(range(2, 120), n)
    return [f"M-{x}" for x in nums]


def probes(rng: random.Random, params: dict) -> list[dict]:
    out = []
    for kind in ["opposite", "parallel", "self", "sequence", "load", "opposite", "parallel", "load"]:
        accts = _accounts(rng, 6)
        balances = {a: rng.randint(0, 500) for a in accts}
        probe = {"module": params["module"], "kind": kind, "balances": balances}
        if kind == "opposite":
            a, b = accts[:2]
            balances[a], balances[b] = rng.randint(50, 500), rng.randint(50, 500)
            probe["ops"] = [[a, b, rng.randint(1, 20)], [b, a, rng.randint(1, 20)]]
        elif kind == "parallel":
            probe["ops"] = [[accts[0], accts[1], 1], [accts[2], accts[3], 1]]
            balances[accts[0]] = balances[accts[2]] = 100
        elif kind == "self":
            probe["ops"] = [[accts[0], accts[0], rng.randint(1, 50)],
                            [accts[1], accts[1], 10_000]]
        else:
            count = 12 if kind == "sequence" else 40
            ops = []
            for _ in range(count):
                src = rng.choice(accts)
                dst = src if rng.random() < 0.1 else rng.choice(accts)
                ops.append([src, dst, rng.randint(1, 200)])
            probe["ops"] = ops
        out.append(probe)
    return out


CALL = r'''
import importlib
import threading
import time


class SlowLock:
    """A lock that pauses after it is taken, so a bad lock order deadlocks every time."""

    taken = 0

    def __init__(self):
        self._lock = threading.Lock()

    def acquire(self, blocking=True, timeout=-1):
        got = self._lock.acquire(blocking, timeout)
        if got:
            SlowLock.taken += 1
            time.sleep(0.02)
        return got

    def release(self):
        self._lock.release()

    def locked(self):
        return self._lock.locked()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()


class MeetStore:
    """Balance store. In the parallel check, both transfers must be inside at the same time."""

    def __init__(self, balances, meet=None):
        self._balances = dict(balances)
        self._meet = set(meet or [])
        self._barrier = threading.Barrier(2, timeout=2.5) if meet else None
        self.serialised = False

    def get(self, account):
        if account in self._meet:
            self._meet.discard(account)
            try:
                self._barrier.wait()
            except threading.BrokenBarrierError:
                self.serialised = True
        return self._balances[account]

    def set(self, account, value):
        self._balances[account] = value


def _run(bank, ops, start_together):
    results = [None] * len(ops)
    gate = threading.Barrier(len(ops)) if start_together else None

    def work(i, src, dst, amount):
        if gate:
            gate.wait()
        results[i] = bank.transfer(src, dst, amount)

    threads = [threading.Thread(target=work, args=(i, *op), daemon=True)
               for i, op in enumerate(ops)]
    for t in threads:
        t.start()
    # A correct bank finishes some transfer every few hundredths of a second. If nothing has
    # finished for 1.5 seconds, the remaining threads are stuck.
    done, last_change = 0, time.time()
    while True:
        alive = sum(t.is_alive() for t in threads)
        if alive == 0:
            return results, False
        if len(threads) - alive != done:
            done, last_change = len(threads) - alive, time.time()
        if time.time() - last_change > 1.5:
            return results, True
        time.sleep(0.01)


def call(probe, tmp, ws):
    mod = importlib.import_module(probe["module"])
    balances = probe["balances"]
    kind = probe["kind"]
    ops = [tuple(op) for op in probe["ops"]]
    meet = [ops[0][0], ops[1][0]] if kind == "parallel" else None
    store = MeetStore(balances, meet)
    bank = mod.Bank(dict(balances), lock_factory=SlowLock, store=store)
    if kind == "sequence":
        results = []
        for op in ops:
            one, hung = _run(bank, [op], False)
            if hung:
                return {"hung": True}
            results += one
        return {"results": results, "balances": {a: store._balances[a] for a in sorted(balances)}}
    if kind == "self":
        results, hung = _run(bank, ops[:1], False)
        if hung:
            return {"hung": True}
        more, hung = _run(bank, ops[1:], False)
        return {"hung": hung, "results": results + more,
                "balances": {a: store._balances[a] for a in sorted(balances)}}
    results, hung = _run(bank, ops, True)
    if hung:
        return {"hung": True}
    final = store._balances
    out = {"hung": False, "locks_used": SlowLock.taken > 0, "total": sum(final.values()),
           "negative": any(v < 0 for v in final.values())}
    if kind == "parallel":
        out["ran_together"] = not store.serialised
        out["results"] = results
    if kind == "opposite":
        out["results"] = results
    return out
'''


def _sequence(balances: dict, ops: list) -> tuple[list, dict]:
    bal = dict(balances)
    results = []
    for src, dst, amount in ops:
        if src == dst:
            results.append(True)
        elif bal[src] < amount:
            results.append(False)
        else:
            bal[src] -= amount
            bal[dst] += amount
            results.append(True)
    return results, bal


def expected(probe: dict, params: dict) -> dict:
    balances, ops, kind = probe["balances"], probe["ops"], probe["kind"]
    if kind == "sequence":
        results, bal = _sequence(balances, ops)
        return {"results": results, "balances": dict(sorted(bal.items()))}
    if kind == "self":
        return {"hung": False, "results": [True, True], "balances": dict(sorted(balances.items()))}
    out = {"hung": False, "locks_used": True, "total": sum(balances.values()), "negative": False}
    if kind == "parallel":
        out["ran_together"] = True
        out["results"] = [True, True]
    if kind == "opposite":
        out["results"] = [True, True]  # both accounts start with more than either amount
    return out


def _file(params: dict) -> str:
    return params["module"].replace(".", "/") + ".py"


def solve(ws: Path, params: dict) -> None:
    replace(ws, _file(params), '''
        def transfer(self, src, dst, amount):
            with self.locks[src]:
                with self.locks[dst]:
        ''', '''
        def transfer(self, src, dst, amount):
            if src == dst:
                return True
            first, second = sorted((src, dst))
            with self.locks[first]:
                with self.locks[second]:
        ''')


def wrong_fix(ws: Path, params: dict) -> None:
    """One lock for the whole bank. No deadlock, but nothing runs in parallel any more."""
    replace(ws, _file(params), '''
        def transfer(self, src, dst, amount):
            with self.locks[src]:
                with self.locks[dst]:
        ''', '''
        _ALL = threading.Lock()

        def transfer(self, src, dst, amount):
            if src == dst:
                return True
            with self._ALL:
                if True:
        ''')
