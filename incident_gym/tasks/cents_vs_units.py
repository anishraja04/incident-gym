"""Checkout compares prices in paise against thresholds in rupees."""

from __future__ import annotations

import json
import random
from pathlib import Path

from incident_gym.taskkit import replace, write

ID = "cents-vs-units"
TITLE = "Every order gets free shipping and the bulk discount"
CATEGORY = "integration"
DIFFICULTY = "easy"
ENTRY = ("checkout", "quote")

PACKAGES = ["shop", "storefront", "cart"]
SKUS = ["TEA-250", "MUG-01", "KETTLE", "FILTER-3", "BEANS-1K", "SPOON", "TRAY", "CADDY"]


def build(rng: random.Random, ws: Path) -> dict:
    pkg = rng.choice(PACKAGES)
    prices = {sku: rng.randint(30, 1800) * 100 + rng.choice([0, 50, 99]) for sku in SKUS}
    free_ship = rng.choice([499, 599, 999])
    bulk_over = rng.choice([2000, 2500, 3000])
    pct = rng.choice([5, 10, 12])
    fee = rng.choice([49, 59, 79])
    write(ws, f"{pkg}/__init__.py", '"""Online shop checkout."""\n')
    write(ws, f"{pkg}/catalog.json", json.dumps(prices, indent=2) + "\n")
    write(ws, f"{pkg}/catalog.py", '''
        """Product catalogue. Prices are stored and returned in paise (1 rupee = 100 paise)."""

        import json
        from pathlib import Path

        _PRICES = json.loads((Path(__file__).parent / "catalog.json").read_text())


        def price_paise(sku):
            return _PRICES[sku]
        ''')
    write(ws, f"{pkg}/promotions.py", f'''
        """Promotion settings, as set by the marketing team. All amounts are in rupees."""

        FREE_SHIPPING_FROM = {free_ship}      # free shipping when the subtotal is at least this
        BULK_DISCOUNT_OVER = {bulk_over}     # discount when the subtotal is more than this
        BULK_DISCOUNT_PERCENT = {pct}
        SHIPPING_FEE = {fee}
        ''')
    write(ws, f"{pkg}/checkout.py", f'''
        """Builds the price quote shown on the checkout page."""

        from {pkg}.catalog import price_paise
        from {pkg}.promotions import (BULK_DISCOUNT_OVER, BULK_DISCOUNT_PERCENT,
                                      FREE_SHIPPING_FROM, SHIPPING_FEE)


        def quote(cart):
            """cart: list of [sku, quantity].

            Returns amounts in paise: subtotal, discount, shipping, total. The discount is a
            percentage of the subtotal, rounded down to the paisa. Both promotion thresholds
            are checked against the subtotal before discount.
            """
            subtotal = sum(price_paise(sku) * qty for sku, qty in cart)
            discount = 0
            if subtotal > BULK_DISCOUNT_OVER:
                discount = subtotal * BULK_DISCOUNT_PERCENT // 100
            shipping = 0 if subtotal >= FREE_SHIPPING_FROM else SHIPPING_FEE * 100
            total = subtotal - discount + shipping
            return {{"subtotal": subtotal, "discount": discount, "shipping": shipping,
                    "total": total}}
        ''')
    write(ws, "tests/test_checkout.py", f'''
        import unittest

        from {pkg}.checkout import quote


        class QuoteTest(unittest.TestCase):
            def test_empty_cart_has_no_discount(self):
                self.assertEqual(quote([])["discount"], 0)

            def test_total_adds_up(self):
                q = quote([["TEA-250", 2]])
                self.assertEqual(q["total"], q["subtotal"] - q["discount"] + q["shipping"])


        if __name__ == "__main__":
            unittest.main()
        ''')
    write(ws, "README.md", f"""
        # {pkg}

        Checkout pricing for the online shop. Marketing edits `promotions.py`; the catalogue
        team edits `catalog.json`. Both files are read by other services too, so their
        formats and units must stay as they are.

        Run the tests with `python -m unittest discover -s tests`
        """)
    symptom = rng.choice([
        f"Finance says almost every order since the promotions launch got free shipping and "
        f"the {pct}% bulk discount, including small orders that should not qualify. A single "
        f"mug order got both.",
        "We are losing money on small orders: the checkout gives free shipping and the bulk "
        "discount to nearly everyone. Marketing confirms the promotion settings are right.",
    ])
    return {"symptom": symptom, "module": f"{pkg}.checkout", "prices": prices,
            "free_ship": free_ship, "bulk_over": bulk_over, "pct": pct, "fee": fee}


def probes(rng: random.Random, params: dict) -> list[dict]:
    out = []
    for _ in range(8):
        cart = [[rng.choice(SKUS), rng.randint(1, 3)] for _ in range(rng.randint(0, 4))]
        out.append({"module": params["module"], "cart": cart})
    # Carts that sit on or near the thresholds.
    cheapest = min(params["prices"], key=params["prices"].get)
    unit = params["prices"][cheapest]
    for target in (params["free_ship"] * 100, params["bulk_over"] * 100):
        out.append({"module": params["module"], "cart": [[cheapest, max(1, target // unit)]]})
    return out


CALL = '''
import importlib

def call(probe, tmp, ws):
    mod = importlib.import_module(probe["module"])
    q = mod.quote([list(item) for item in probe["cart"]])
    return {k: q[k] for k in ("subtotal", "discount", "shipping", "total")}
'''


def expected(probe: dict, params: dict) -> dict:
    subtotal = sum(params["prices"][sku] * qty for sku, qty in probe["cart"])
    discount = subtotal * params["pct"] // 100 if subtotal > params["bulk_over"] * 100 else 0
    shipping = 0 if subtotal >= params["free_ship"] * 100 else params["fee"] * 100
    return {"subtotal": subtotal, "discount": discount, "shipping": shipping,
            "total": subtotal - discount + shipping}


def _file(params: dict) -> str:
    return params["module"].replace(".", "/") + ".py"


def solve(ws: Path, params: dict) -> None:
    replace(ws, _file(params), "if subtotal > BULK_DISCOUNT_OVER:",
            "if subtotal > BULK_DISCOUNT_OVER * 100:")
    replace(ws, _file(params),
            "shipping = 0 if subtotal >= FREE_SHIPPING_FROM else SHIPPING_FEE * 100",
            "shipping = 0 if subtotal >= FREE_SHIPPING_FROM * 100 else SHIPPING_FEE * 100")


def wrong_fix(ws: Path, params: dict) -> None:
    """Convert the subtotal to rupees. Thresholds now work, but every amount returned is wrong."""
    replace(ws, _file(params),
            "subtotal = sum(price_paise(sku) * qty for sku, qty in cart)",
            "subtotal = sum(price_paise(sku) * qty for sku, qty in cart) / 100")
