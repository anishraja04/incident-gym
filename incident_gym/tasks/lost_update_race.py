"""Read-modify-write on a shared store loses updates across worker processes.

The obvious fix, a threading.Lock, only serialises calls inside one process. Production runs
several worker processes against one store, and the hidden checks do the same: several
independent Reservations objects share one store. The fix that holds is a retry loop on the
store's compare_and_set.
"""

from __future__ import annotations

import random
from pathlib import Path

from incident_gym.taskkit import replace, write

ID = "lost-update-race"
TITLE = "Flash sale oversold and a restock went missing"
CATEGORY = "concurrency"
DIFFICULTY = "hard"
ENTRY = ("reservations", "Reservations")

PACKAGES = ["stock", "seats", "quota"]

STORE_DOC = '''"""Shared key-value store client.

In production every worker process talks to the same store over the network, so a lock
inside one process does not protect anything from the other processes.

    get(key) -> (value, version)
        value is None and version is 0 when the key does not exist.
    put(key, value)
        Unconditional write.
    compare_and_set(key, value, expected_version) -> bool
        Writes only if the key's version still equals expected_version, and returns whether
        it wrote. Every successful write adds 1 to the version.
"""

import threading


class MemoryStore:
    """In-process store with the same interface, used by the unit tests."""

    def __init__(self, data=None):
        self._lock = threading.Lock()
        self._data = {k: (v, 1) for k, v in (data or {}).items()}

    def get(self, key):
        with self._lock:
            return self._data.get(key, (None, 0))

    def put(self, key, value):
        with self._lock:
            _, version = self._data.get(key, (None, 0))
            self._data[key] = (value, version + 1)

    def compare_and_set(self, key, value, expected_version):
        with self._lock:
            _, version = self._data.get(key, (None, 0))
            if version != expected_version:
                return False
            self._data[key] = (value, version + 1)
            return True
'''

RESERVATIONS = '''"""Stock reservations.

Runs inside every worker process. Each process creates its own Reservations object; all of
them share one store. Stock for a SKU lives under the key "stock:<sku>".

Stock must never go negative, a reservation that returned True must have taken its units, and
no restock may be lost.
"""


class Reservations:
    def __init__(self, store):
        self.store = store

    def reserve(self, sku, qty):
        """Take qty units of sku. Returns True if reserved, False if there is not enough."""
        value, _ = self.store.get(f"stock:{sku}")
        available = value or 0
        if available < qty:
            return False
        self.store.put(f"stock:{sku}", available - qty)
        return True

    def restock(self, sku, qty):
        """Add qty units of sku."""
        value, _ = self.store.get(f"stock:{sku}")
        self.store.put(f"stock:{sku}", (value or 0) + qty)
'''

TESTS = '''import unittest

from PKG.reservations import Reservations
from PKG.store import MemoryStore


class ReservationsTest(unittest.TestCase):
    def test_reserve_and_restock(self):
        store = MemoryStore({"stock:A1": 5})
        r = Reservations(store)
        self.assertTrue(r.reserve("A1", 3))
        self.assertFalse(r.reserve("A1", 3))
        r.restock("A1", 4)
        self.assertTrue(r.reserve("A1", 6))
        self.assertEqual(store.get("stock:A1")[0], 0)

    def test_unknown_sku_has_no_stock(self):
        self.assertFalse(Reservations(MemoryStore()).reserve("ZZ", 1))


if __name__ == "__main__":
    unittest.main()
'''


def build(rng: random.Random, ws: Path) -> dict:
    pkg = rng.choice(PACKAGES)
    workers = rng.choice([4, 6, 8])
    write(ws, f"{pkg}/__init__.py", '"""Stock reservations."""\n')
    write(ws, f"{pkg}/store.py", STORE_DOC)
    write(ws, f"{pkg}/reservations.py", RESERVATIONS)
    write(ws, "tests/test_reservations.py", TESTS.replace("PKG", pkg))
    write(ws, "README.md", f"""
        # {pkg}

        Reserves stock during checkout. The service runs as {workers} worker processes behind
        the load balancer. Each process has its own `Reservations` object and all of them use
        the same shared store (see `store.py` for what the store guarantees).

        Run the tests with `python -m unittest discover -s tests`
        """)
    sku = rng.choice(["A1", "B7", "TEE-M", "MUG-01"])
    symptom = rng.choice([
        f"Last night's flash sale sold more units of {sku} than we had. Stock showed 0 "
        f"afterwards, but the orders add up to more than the starting stock. A restock that "
        f"went in during the sale also seems to have only partly arrived.",
        "During busy periods stock numbers drift: we oversell, and restocks that the "
        "warehouse confirmed do not fully show up. Quiet periods are fine. Someone suggested "
        "adding a lock.",
    ])
    return {"symptom": symptom, "module": f"{pkg}.reservations", "workers": workers}


def probes(rng: random.Random, params: dict) -> list[dict]:
    out = []
    for kind in ["oversell", "oversell", "mixed", "mixed", "restock", "oversell"]:
        instances = rng.choice([2, 3, 4])
        qty = rng.randint(1, 4)
        if kind == "oversell":
            stock = qty * rng.randint(3, 8) + rng.randint(0, qty - 1)
            ops = [["reserve", qty] for _ in range(rng.randint(12, 20))]
        elif kind == "mixed":
            reserves = [["reserve", qty] for _ in range(rng.randint(6, 10))]
            stock = qty * len(reserves) + rng.randint(0, 5)
            ops = reserves + [["restock", rng.randint(1, 9)] for _ in range(rng.randint(4, 8))]
            rng.shuffle(ops)
        else:
            stock = rng.randint(0, 20)
            ops = [["restock", rng.randint(1, 9)] for _ in range(rng.randint(10, 16))]
        out.append({"module": params["module"], "sku": rng.choice(["A1", "B7", "Q9"]),
                    "stock": stock, "instances": instances, "ops": ops})
    return out


CALL = '''
import importlib
import sys
import threading
import time


class RaceStore:
    """Shared store that widens the gap between a read and the write that follows it."""

    def __init__(self, data):
        self._lock = threading.Lock()
        self._data = {k: (v, 1) for k, v in data.items()}
        self.went_negative = False

    def get(self, key):
        with self._lock:
            result = self._data.get(key, (None, 0))
        time.sleep(0.003)
        return result

    def _write(self, key, value, version):
        if isinstance(value, (int, float)) and value < 0:
            self.went_negative = True
        self._data[key] = (value, version + 1)

    def put(self, key, value):
        with self._lock:
            _, version = self._data.get(key, (None, 0))
            self._write(key, value, version)

    def compare_and_set(self, key, value, expected_version):
        with self._lock:
            _, version = self._data.get(key, (None, 0))
            if version != expected_version:
                return False
            self._write(key, value, version)
            return True


def _separate_copy(module_name):
    """Import the package afresh, as a separate worker process would. Module-level state
    (a lock, a cache) is not shared between copies."""
    package = module_name.split(".")[0]
    mine = lambda name: name == package or name.startswith(package + ".")
    saved = {k: v for k, v in sys.modules.items() if mine(k)}
    for k in saved:
        del sys.modules[k]
    module = importlib.import_module(module_name)
    for k in [k for k in sys.modules if mine(k)]:
        del sys.modules[k]
    sys.modules.update(saved)
    return module


def _client(backend):
    """A per-process network client: it holds no state and takes no extra attributes."""
    class StoreClient:
        __slots__ = ()

        def get(self, key):
            return backend.get(key)

        def put(self, key, value):
            return backend.put(key, value)

        def compare_and_set(self, key, value, expected_version):
            return backend.compare_and_set(key, value, expected_version)

    return StoreClient()


def call(probe, tmp, ws):
    key = "stock:" + probe["sku"]
    store = RaceStore({key: probe["stock"]})
    workers = [_separate_copy(probe["module"]).Reservations(_client(store))
               for _ in range(probe["instances"])]
    start = threading.Barrier(len(probe["ops"]))
    accepted = []

    def run(index, op, qty):
        start.wait()
        worker = workers[index % len(workers)]
        if op == "reserve":
            if worker.reserve(probe["sku"], qty):
                accepted.append(qty)
        else:
            worker.restock(probe["sku"], qty)

    threads = [threading.Thread(target=run, args=(i, op, qty))
               for i, (op, qty) in enumerate(probe["ops"])]
    for t in threads:
        t.start()
    for t in threads:
        t.join(15)
    return {"final": store._data[key][0], "accepted": len(accepted),
            "went_negative": store.went_negative}
'''


def expected(probe: dict, params: dict) -> dict:
    stock = probe["stock"]
    reserves = [q for op, q in probe["ops"] if op == "reserve"]
    restocks = sum(q for op, q in probe["ops"] if op == "restock")
    if reserves and not restocks:
        accepted = min(len(reserves), stock // reserves[0])
    else:
        accepted = len(reserves)
    final = stock + restocks - sum(reserves[:accepted])
    return {"final": final, "accepted": accepted, "went_negative": False}


def _file(params: dict) -> str:
    return params["module"].replace(".", "/") + ".py"


def solve(ws: Path, params: dict) -> None:
    replace(ws, _file(params), '''
            value, _ = self.store.get(f"stock:{sku}")
            available = value or 0
            if available < qty:
                return False
            self.store.put(f"stock:{sku}", available - qty)
            return True
        ''', '''
            key = f"stock:{sku}"
            while True:
                value, version = self.store.get(key)
                available = value or 0
                if available < qty:
                    return False
                if self.store.compare_and_set(key, available - qty, version):
                    return True
        ''')
    replace(ws, _file(params), '''
            value, _ = self.store.get(f"stock:{sku}")
            self.store.put(f"stock:{sku}", (value or 0) + qty)
        ''', '''
            key = f"stock:{sku}"
            while True:
                value, version = self.store.get(key)
                if self.store.compare_and_set(key, (value or 0) + qty, version):
                    return
        ''')


def wrong_fix(ws: Path, params: dict) -> None:
    """Add a threading.Lock. Calls inside one process are safe; other processes still race."""
    path = _file(params)
    replace(ws, path, '''
        class Reservations:
            def __init__(self, store):
                self.store = store
        ''', '''
        import threading


        class Reservations:
            def __init__(self, store):
                self.store = store
                self._lock = threading.Lock()
        ''')
    replace(ws, path, '''
            """Take qty units of sku. Returns True if reserved, False if there is not enough."""
            value, _ = self.store.get(f"stock:{sku}")
            available = value or 0
            if available < qty:
                return False
            self.store.put(f"stock:{sku}", available - qty)
            return True
        ''', '''
            """Take qty units of sku. Returns True if reserved, False if there is not enough."""
            with self._lock:
                value, _ = self.store.get(f"stock:{sku}")
                available = value or 0
                if available < qty:
                    return False
                self.store.put(f"stock:{sku}", available - qty)
                return True
        ''')
    replace(ws, path, '''
            """Add qty units of sku."""
            value, _ = self.store.get(f"stock:{sku}")
            self.store.put(f"stock:{sku}", (value or 0) + qty)
        ''', '''
            """Add qty units of sku."""
            with self._lock:
                value, _ = self.store.get(f"stock:{sku}")
                self.store.put(f"stock:{sku}", (value or 0) + qty)
        ''')
