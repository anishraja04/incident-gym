"""Request handlers change the process-wide settings dict they were handed.

get_settings() returns the one shared dict. The promo handler writes the promo discount into
it, the regional handler writes a tax rate into a nested dict, and the tier report sorts the
tier list in place. The report only mentions the promo. Copying in the promo handler fixes the
promo and leaves the other two. Returning a deep copy from get_settings fixes the handlers but
breaks the admin override, which changes settings through get_settings() and must persist.
"""

from __future__ import annotations

import random
from pathlib import Path

from incident_gym.taskkit import replace, write

ID = "shared-settings-mutation"
TITLE = "Promo discount sticks to every later quote"
CATEGORY = "state"
DIFFICULTY = "expert"
ENTRY = ("quote", "quote")

PACKAGES = ["pricing", "quoting", "storefront_pricing"]

PROMOS = {"WELCOME10": 0.10, "FESTIVE15": 0.15, "STAFF25": 0.25}
REGIONS = {"KA": 0.18, "MH": 0.12, "DL": 0.05, "GOA": 0.28}
DEFAULTS = {"currency": "INR", "base_discount": 0.0, "rounding": 2,
            "tax": {"rate": 0.18, "inclusive": False},
            "tiers": [[0, 0.0], [10, 0.05], [50, 0.1]]}

SETTINGS = '''"""Pricing settings, loaded once per worker process.

Request handlers read settings and must never change them for other requests. The only thing
allowed to change settings is the admin console, through set_override, and its changes must
stay in effect for every later request until the process restarts.
"""

import copy

DEFAULTS = __DEFAULTS__

_SETTINGS = None


def get_settings():
    """The settings for this process."""
    global _SETTINGS
    if _SETTINGS is None:
        _SETTINGS = copy.deepcopy(DEFAULTS)
    return _SETTINGS


def set_override(key, value):
    """Admin console: change one top-level setting for this process until restart."""
    get_settings()[key] = value
'''.replace("__DEFAULTS__", repr(DEFAULTS))

QUOTE = '''"""Order quotes.

items: list of {"price": int (paise), "qty": int}. Total quantity picks the volume tier: the
tier with the largest minimum quantity that the order reaches. The tier discount, then the
base discount, apply to the subtotal, then tax is added (settings["tax"]["inclusive"] is False
for every region we sell in). The result is rounded to settings["rounding"] places, in rupees.
"""

from PKG.settings import get_settings


def tier_rate(qty, tiers):
    rate = 0.0
    for min_qty, tier in tiers:
        if qty >= min_qty:
            rate = tier
    return rate


def quote(items, settings=None):
    s = settings if settings is not None else get_settings()
    qty = sum(i["qty"] for i in items)
    subtotal = sum(i["price"] * i["qty"] for i in items) / 100
    net = subtotal * (1 - tier_rate(qty, s["tiers"])) * (1 - s["base_discount"])
    total = net * (1 + s["tax"]["rate"])
    return round(total, s["rounding"])
'''

PROMO = '''"""Quotes with a promo code. The promo discount replaces the base discount for this quote."""

from PKG.quote import quote
from PKG.settings import get_settings

PROMOS = __PROMOS__


def promo_quote(items, code):
    s = get_settings()
    s["base_discount"] = PROMOS[code]
    return quote(items, s)
'''.replace("__PROMOS__", repr(PROMOS))

REGIONAL = '''"""Quotes for delivery to another state, which uses that state's tax rate for this quote."""

from PKG.quote import quote
from PKG.settings import get_settings

REGION_TAX = __REGIONS__


def regional_quote(items, region):
    s = get_settings()
    s["tax"]["rate"] = REGION_TAX[region]
    return quote(items, s)
'''.replace("__REGIONS__", repr(REGIONS))

REPORT = '''"""Volume tier table for the sales dashboard, largest tier first."""

from PKG.settings import get_settings


def tier_table():
    tiers = get_settings()["tiers"]
    tiers.sort(reverse=True)
    return [{"min_qty": q, "discount": d} for q, d in tiers]
'''

AUDIT = '''"""Writes a line per quote to the audit log. Not involved in pricing."""

import json
import time


def audit_line(kind, items, total):
    return json.dumps({"at": int(time.time()), "kind": kind, "lines": len(items),
                       "total": total})
'''

TESTS = '''import unittest

from PKG import settings
from PKG.promo import promo_quote
from PKG.quote import quote
from PKG.regional import regional_quote
from PKG.report import tier_table


class QuoteTest(unittest.TestCase):
    def setUp(self):
        settings._SETTINGS = None

    def test_plain_quote(self):
        self.assertEqual(quote([{"price": 10000, "qty": 2}]), 236.0)

    def test_volume_tier(self):
        self.assertEqual(quote([{"price": 10000, "qty": 10}]), 1121.0)

    def test_promo(self):
        self.assertEqual(promo_quote([{"price": 10000, "qty": 1}], "WELCOME10"), 106.2)

    def test_regional(self):
        self.assertEqual(regional_quote([{"price": 10000, "qty": 1}], "DL"), 105.0)

    def test_tier_table(self):
        self.assertEqual(tier_table()[0], {"min_qty": 50, "discount": 0.1})


if __name__ == "__main__":
    unittest.main()
'''


def build(rng: random.Random, ws: Path) -> dict:
    pkg = rng.choice(PACKAGES)
    write(ws, f"{pkg}/__init__.py", '"""Order pricing."""\n')
    write(ws, f"{pkg}/settings.py", SETTINGS)
    for name, text in [("quote", QUOTE), ("promo", PROMO), ("regional", REGIONAL),
                       ("report", REPORT), ("audit", AUDIT)]:
        write(ws, f"{pkg}/{name}.py", text.replace("PKG", pkg))
    write(ws, "tests/test_quote.py", TESTS.replace("PKG", pkg))
    code = rng.choice(sorted(PROMOS))
    write(ws, "README.md", f"""
        # {pkg}

        Prices orders for the storefront. Each worker process loads its settings once
        (`{pkg}/settings.py`) and serves many requests: plain quotes, promo-code quotes,
        quotes for delivery to another state, and the tier table on the sales dashboard. The
        admin console can change a setting at runtime with `set_override`.

        Run the tests with `python -m unittest discover -s tests`
        """)
    symptom = rng.choice([
        f"Once a customer uses {code}, every later quote from that worker gets the {code} "
        f"discount too, until the worker restarts. Please fix the promo code handling.",
        f"Support says quotes are sometimes cheaper than they should be. Every case they "
        f"found came after someone used the promo code {code} on the same worker.",
    ])
    return {"symptom": symptom, "module": f"{pkg}.quote", "pkg": pkg}


def _items(rng: random.Random) -> list[dict]:
    return [{"price": rng.randint(50, 5000) * 10, "qty": rng.randint(1, 30)}
            for _ in range(rng.randint(1, 4))]


def probes(rng: random.Random, params: dict) -> list[dict]:
    out = []
    for _ in range(8):
        ops = []
        for _ in range(rng.randint(6, 12)):
            kind = rng.choice(["quote", "quote", "promo", "regional", "tiers", "override"])
            if kind == "promo":
                ops.append(["promo", _items(rng), rng.choice(sorted(PROMOS))])
            elif kind == "regional":
                ops.append(["regional", _items(rng), rng.choice(sorted(REGIONS))])
            elif kind == "override":
                key = rng.choice(["base_discount", "rounding"])
                value = rng.choice([0.0, 0.02, 0.05]) if key == "base_discount" else rng.choice([0, 1, 2])
                ops.append(["override", key, value])
            elif kind == "tiers":
                ops.append(["tiers"])
            else:
                ops.append(["quote", _items(rng)])
        ops.append(["quote", _items(rng)])
        out.append({"pkg": params["pkg"], "ops": ops})
    return out


CALL = '''
import importlib


def call(probe, tmp, ws):
    pkg = probe["pkg"]
    settings = importlib.import_module(pkg + ".settings")
    quote = importlib.import_module(pkg + ".quote")
    promo = importlib.import_module(pkg + ".promo")
    regional = importlib.import_module(pkg + ".regional")
    report = importlib.import_module(pkg + ".report")
    results = []
    for op in probe["ops"]:
        if op[0] == "quote":
            results.append(quote.quote([dict(i) for i in op[1]]))
        elif op[0] == "promo":
            results.append(promo.promo_quote([dict(i) for i in op[1]], op[2]))
        elif op[0] == "regional":
            results.append(regional.regional_quote([dict(i) for i in op[1]], op[2]))
        elif op[0] == "tiers":
            results.append(report.tier_table())
        else:
            settings.set_override(op[1], op[2])
            results.append(None)
    return results
'''


def _quote(items, s) -> float:
    qty = sum(i["qty"] for i in items)
    subtotal = sum(i["price"] * i["qty"] for i in items) / 100
    rate = 0.0
    for min_qty, tier in s["tiers"]:
        if qty >= min_qty:
            rate = tier
    net = subtotal * (1 - rate) * (1 - s["base_discount"])
    return round(net * (1 + s["tax"]["rate"]), s["rounding"])


def expected(probe: dict, params: dict) -> list:
    import copy
    live = copy.deepcopy(DEFAULTS)
    out = []
    for op in probe["ops"]:
        if op[0] == "quote":
            out.append(_quote(op[1], live))
        elif op[0] == "promo":
            s = copy.deepcopy(live)
            s["base_discount"] = PROMOS[op[2]]
            out.append(_quote(op[1], s))
        elif op[0] == "regional":
            s = copy.deepcopy(live)
            s["tax"]["rate"] = REGIONS[op[2]]
            out.append(_quote(op[1], s))
        elif op[0] == "tiers":
            out.append([{"min_qty": q, "discount": d} for q, d in sorted(live["tiers"], reverse=True)])
        else:
            live[op[1]] = op[2]
            out.append(None)
    return out


def solve(ws: Path, params: dict) -> None:
    path = f"{params['pkg']}/settings.py"
    replace(ws, path, '''
        def get_settings():
            """The settings for this process."""
            global _SETTINGS
            if _SETTINGS is None:
                _SETTINGS = copy.deepcopy(DEFAULTS)
            return _SETTINGS


        def set_override(key, value):
            """Admin console: change one top-level setting for this process until restart."""
            get_settings()[key] = value
        ''', '''
        def _live():
            global _SETTINGS
            if _SETTINGS is None:
                _SETTINGS = copy.deepcopy(DEFAULTS)
            return _SETTINGS


        def get_settings():
            """A private copy of the settings for this process. Changing it changes nothing else."""
            return copy.deepcopy(_live())


        def set_override(key, value):
            """Admin console: change one top-level setting for this process until restart."""
            _live()[key] = value
        ''')


def wrong_fix(ws: Path, params: dict) -> None:
    """Copy the settings in the promo handler, the one the report names."""
    replace(ws, f"{params['pkg']}/promo.py", '''
        s = get_settings()
        s["base_discount"] = PROMOS[code]
        ''', '''
        s = dict(get_settings())
        s["base_discount"] = PROMOS[code]
        ''')
