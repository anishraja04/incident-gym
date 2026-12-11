"""Quote cache is keyed on the whole request, so it never hits and grows forever."""

from __future__ import annotations

import random
from collections import OrderedDict
from pathlib import Path

from incident_gym.taskkit import replace, write

ID = "cache-never-hits"
TITLE = "Pricing service memory keeps growing and the backend is overloaded"
CATEGORY = "resource"
DIFFICULTY = "hard"
ENTRY = ("quotes", "QuoteService")

PACKAGES = ["pricing", "quotes_api", "rates"]
SKUS = ["ab-100", "AB-100", " ab-100", "cd-220", "CD-220", "ef-9", "gh-31", "ij-7"]
REGIONS = ["in", "IN", "eu", "EU", "us"]
CURRENCIES = ["inr", "INR", "eur", "usd", "USD"]

BACKEND = '''
class GraderBackend:
    def __init__(self):
        self.calls = []
        self.versions = {}

    def fetch(self, sku, region, currency):
        key = (sku, region, currency)
        self.calls.append(list(key))
        self.versions[key] = self.versions.get(key, 0) + 1
        base = sum(ord(c) for c in sku + region + currency)
        return {"price": base * 10 + self.versions[key]}
'''


def build(rng: random.Random, ws: Path) -> dict:
    pkg = rng.choice(PACKAGES)
    write(ws, f"{pkg}/__init__.py", '"""Price quotes."""\n')
    write(ws, f"{pkg}/quotes.py", '''
        """Quote service with a cache in front of the slow pricing backend.

        Cache rules are in README.md.
        """

        import json
        import time


        class QuoteService:
            def __init__(self, backend, clock=time.monotonic, ttl=60.0, max_entries=128):
                self.backend = backend
                self.clock = clock
                self.ttl = ttl
                self.max_entries = max_entries
                self._cache = {}

            def get_quote(self, request):
                """request: {"sku", "region", "currency", "request_id", "sent_at"}.
                Returns the backend's quote dict."""
                key = json.dumps(request, sort_keys=True)
                if key in self._cache:
                    return self._cache[key]
                quote = self.backend.fetch(request["sku"], request["region"], request["currency"])
                self._cache[key] = quote
                return quote
        ''')
    ttl, cap = rng.choice([30.0, 60.0, 120.0, 300.0]), rng.choice([128, 256, 512, 1024])
    replace(ws, f"{pkg}/quotes.py",
            "def __init__(self, backend, clock=time.monotonic, ttl=60.0, max_entries=128):",
            f"def __init__(self, backend, clock=time.monotonic, ttl={ttl}, max_entries={cap}):")
    write(ws, "tests/test_quotes.py", f'''
        import unittest

        from {pkg}.quotes import QuoteService


        class Backend:
            def __init__(self):
                self.calls = 0

            def fetch(self, sku, region, currency):
                self.calls += 1
                return {{"price": 100}}


        class QuoteTest(unittest.TestCase):
            def test_returns_backend_quote(self):
                service = QuoteService(Backend())
                quote = service.get_quote({{"sku": "AB-1", "region": "IN", "currency": "INR",
                                           "request_id": "r1", "sent_at": 1.0}})
                self.assertEqual(quote, {{"price": 100}})


        if __name__ == "__main__":
            unittest.main()
        ''')
    write(ws, "README.md", f"""
        # {pkg}

        Serves price quotes. The pricing backend is slow and rate limited, so quotes are
        cached.

        ## Cache rules

        1. The cache key is the product, region and currency. SKUs are compared after
           trimming spaces at both ends and upper-casing; region and currency are upper-cased. Two
           requests for `ab-100 / in / inr` and `AB-100 / IN / INR` are the same quote.
        2. The backend is always called with the normalised values.
        3. A quote fetched at time t can be served while `now - t < ttl`. After that it is
           fetched again.
        4. The cache holds at most `max_entries` quotes. When a new quote would go over the
           limit, the least recently used one is dropped. Serving a quote from the cache
           counts as using it. An expired quote still holds its place until it is fetched
           again or dropped as least recently used; there is no separate purge.
        5. `request_id` and `sent_at` are for logging only.

        Run the tests with `python -m unittest discover -s tests`
        """)
    symptom = rng.choice([
        "The pricing service's memory grows all day until it is restarted, and the pricing "
        "backend team says we call them for every single request even though most requests "
        "are for the same few products. There is supposed to be a cache.",
        "Our backend bill for pricing calls went up ten times and the quote service gets "
        "killed for running out of memory every few hours. The cache does not seem to do "
        "anything.",
    ])
    return {"symptom": symptom, "module": f"{pkg}.quotes"}


def probes(rng: random.Random, params: dict) -> list[dict]:
    out = []
    for i in range(6):
        now = 1000.0
        requests = []
        for n in range(rng.randint(18, 30)):
            now += rng.choice([0.5, 1, 2, 5, 12, 30])
            requests.append({"sku": rng.choice(SKUS), "region": rng.choice(REGIONS),
                             "currency": rng.choice(CURRENCIES),
                             "request_id": f"r{i}-{n}-{rng.randint(0, 99999)}",
                             "sent_at": now, "_now": now})
        out.append({"module": params["module"], "ttl": rng.choice([20.0, 45.0, 60.0]),
                    "max_entries": rng.choice([2, 3, 4]), "requests": requests})
    out.extend(_targeted(rng, params))
    return out


def _req(rng: random.Random, tag: str, sku: str, now: float) -> dict:
    variant = rng.choice([sku, sku.upper(), f" {sku}"])
    return {"sku": variant, "region": rng.choice(["in", "IN"]), "currency": "INR",
            "request_id": f"{tag}-{rng.randint(0, 99999)}", "sent_at": now, "_now": now}


def _targeted(rng: random.Random, params: dict) -> list[dict]:
    """Two cases that always exercise the TTL boundary and LRU recency on a hit."""
    a, b, c = rng.sample(["ab-100", "cd-220", "ef-9", "gh-31", "ij-7"], 3)
    ttl = rng.choice([20.0, 45.0, 60.0])
    t0 = 1000.0 + rng.randint(0, 50)
    boundary = [_req(rng, "ttl", a, t0), _req(rng, "ttl", a, t0 + ttl - 0.5),
                _req(rng, "ttl", a, t0 + ttl), _req(rng, "ttl", a, t0 + ttl + 0.5)]
    lru = [_req(rng, "lru", a, t0), _req(rng, "lru", b, t0 + 1), _req(rng, "lru", a, t0 + 2),
           _req(rng, "lru", c, t0 + 3), _req(rng, "lru", a, t0 + 4), _req(rng, "lru", b, t0 + 5)]
    return [{"module": params["module"], "ttl": ttl, "max_entries": 3, "requests": boundary},
            {"module": params["module"], "ttl": 300.0, "max_entries": 2, "requests": lru}]


CALL = '''
import importlib

BACKEND = __BACKEND__

def call(probe, tmp, ws):
    mod = importlib.import_module(probe["module"])
    ns = {}
    exec(BACKEND, ns)
    backend = ns["GraderBackend"]()
    clock = {"now": 0.0}
    service = mod.QuoteService(backend, clock=lambda: clock["now"], ttl=probe["ttl"],
                               max_entries=probe["max_entries"])
    prices = []
    for req in probe["requests"]:
        clock["now"] = req["_now"]
        payload = {k: v for k, v in req.items() if k != "_now"}
        prices.append(service.get_quote(payload)["price"])
    return {"prices": prices, "backend_calls": backend.calls}
'''.replace("__BACKEND__", repr(BACKEND))


def expected(probe: dict, params: dict) -> dict:
    ns: dict = {}
    exec(BACKEND, ns)
    backend = ns["GraderBackend"]()
    cache: OrderedDict = OrderedDict()
    prices = []
    for req in probe["requests"]:
        now = req["_now"]
        key = (req["sku"].strip().upper(), req["region"].upper(), req["currency"].upper())
        hit = cache.get(key)
        if hit is not None and now - hit[0] < probe["ttl"]:
            cache.move_to_end(key)
            prices.append(hit[1]["price"])
            continue
        quote = backend.fetch(*key)
        cache.pop(key, None)
        cache[key] = (now, quote)
        while len(cache) > probe["max_entries"]:
            cache.popitem(last=False)
        prices.append(quote["price"])
    return {"prices": prices, "backend_calls": backend.calls}


def _file(params: dict) -> str:
    return params["module"].replace(".", "/") + ".py"


def solve(ws: Path, params: dict) -> None:
    replace(ws, _file(params), '''
                key = json.dumps(request, sort_keys=True)
                if key in self._cache:
                    return self._cache[key]
                quote = self.backend.fetch(request["sku"], request["region"], request["currency"])
                self._cache[key] = quote
                return quote
        ''', '''
                key = (request["sku"].strip().upper(), request["region"].upper(),
                       request["currency"].upper())
                now = self.clock()
                entry = self._cache.get(key)
                if entry is not None and now - entry[0] < self.ttl:
                    self._cache.move_to_end(key)
                    return entry[1]
                quote = self.backend.fetch(*key)
                self._cache.pop(key, None)
                self._cache[key] = (now, quote)
                while len(self._cache) > self.max_entries:
                    self._cache.popitem(last=False)
                return quote
        ''')
    replace(ws, _file(params), "self._cache = {}", "self._cache = OrderedDict()")
    replace(ws, _file(params), "import json", "from collections import OrderedDict")


def wrong_fix(ws: Path, params: dict) -> None:
    """Bound the cache size. Memory stops growing, but the cache still never hits."""
    replace(ws, _file(params), '''
                self._cache[key] = quote
                return quote
        ''', '''
                self._cache[key] = quote
                while len(self._cache) > self.max_entries:
                    self._cache.pop(next(iter(self._cache)))
                return quote
        ''')
