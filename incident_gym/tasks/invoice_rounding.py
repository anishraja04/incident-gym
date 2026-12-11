"""Invoice totals use floats and round only once at the end."""

from __future__ import annotations

import json
import random
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from incident_gym.taskkit import replace, write

ID = "invoice-rounding"
TITLE = "Invoice totals are off by one minor unit"
CATEGORY = "data-correctness"
DIFFICULTY = "medium"
ENTRY = ("totals", "invoice_total")

PACKAGES = ["invoicing", "billing", "accounts"]
MINOR = {"INR": 2, "USD": 2, "EUR": 2, "JPY": 0, "KWD": 3}
RATES = ["0.05", "0.12", "0.18", "0.28", "0.075", "0.2"]


def _q(value: Decimal, places: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def _price(rng: random.Random, currency: str) -> str:
    places = MINOR[currency] + 1
    whole = rng.randint(0, 400 if currency != "JPY" else 40000)
    frac = rng.randint(0, 10**places - 1)
    if rng.random() < 0.6:
        frac = (frac // 10) * 10 + 5
    return f"{whole}.{frac:0{places}d}"


def _invoice(rng: random.Random, currency: str) -> dict:
    lines = [{"qty": rng.randint(1, 9), "unit_price": _price(rng, currency),
              "tax_rate": rng.choice(RATES)} for _ in range(rng.randint(2, 6))]
    return {"currency": currency, "lines": lines}


def build(rng: random.Random, ws: Path) -> dict:
    pkg = rng.choice(PACKAGES)
    write(ws, f"{pkg}/__init__.py", '"""Invoice calculations."""\n')
    write(ws, f"{pkg}/totals.py", '''
        """Invoice totals. The rounding rules are in README.md."""

        MINOR_UNITS = {"INR": 2, "USD": 2, "EUR": 2, "JPY": 0, "KWD": 3}


        def line_net(qty, unit_price):
            return qty * float(unit_price)


        def invoice_total(lines, currency="INR"):
            """lines: list of {"qty": int, "unit_price": str, "tax_rate": str}.

            Returns the invoice total as a string with the currency's number of decimals.
            """
            total = 0.0
            for line in lines:
                net = line_net(line["qty"], line["unit_price"])
                tax = net * float(line["tax_rate"])
                total += net + tax
            places = MINOR_UNITS[currency]
            return f"{round(total, places):.{places}f}"
        ''')
    write(ws, "tests/test_totals.py", f'''
        import unittest

        from {pkg}.totals import invoice_total


        class TotalsTest(unittest.TestCase):
            def test_whole_numbers(self):
                lines = [{{"qty": 2, "unit_price": "100.00", "tax_rate": "0.18"}}]
                self.assertEqual(invoice_total(lines, "INR"), "236.00")

            def test_yen_has_no_decimals(self):
                lines = [{{"qty": 1, "unit_price": "1000", "tax_rate": "0.1"}}]
                self.assertEqual(invoice_total(lines, "JPY"), "1100")


        if __name__ == "__main__":
            unittest.main()
        ''')
    write(ws, "README.md", f"""
        # {pkg}

        Invoice totals must match the accounting system exactly, to the minor unit.

        ## Rounding rules (agreed with finance)

        1. Each line's net amount is quantity times unit price, rounded to the currency's
           minor unit.
        2. Each line's tax is the rounded net amount times the tax rate, rounded to the
           currency's minor unit.
        3. The invoice total is the sum of the rounded net amounts and the rounded taxes.
        4. Rounding is half up: 0.125 becomes 0.13, never 0.12.

        Minor units: INR, USD, EUR have 2 decimals. JPY has 0. KWD has 3.

        Run the tests with `python -m unittest discover -s tests`
        """)
    sample = _invoice(rng, rng.choice(["INR", "KWD", "JPY"]))
    total = expected({"invoice": sample}, {})
    (ws / "data").mkdir(exist_ok=True)
    (ws / "data" / "flagged_invoice.json").write_text(json.dumps(
        {"invoice": sample, "accounting_system_total": total}, indent=2) + "\n",
        encoding="utf-8")
    symptom = rng.choice([
        "Finance flagged invoices where our total is one minor unit different from the "
        "accounting system. Not every invoice, maybe one in five. One of them, with the "
        "accounting system's figure, is in data/flagged_invoice.json.",
        "Some invoice totals are off by one minor unit compared to the accounting system, "
        "mostly when unit prices have a third decimal. Customers in Kuwait and Japan report it "
        "too. The rules finance agreed are in README.md.",
    ])
    return {"symptom": symptom, "module": f"{pkg}.totals"}


def probes(rng: random.Random, params: dict) -> list[dict]:
    currencies = ["INR", "INR", "USD", "EUR", "JPY", "KWD", "INR", "KWD"]
    cases = [{"module": params["module"], "invoice": _invoice(rng, c)} for c in currencies]
    # Tax per line gives 0.03 here, tax on the summed net gives 0.02. This case tells the two
    # rules apart on every seed, so the known cases always settle which one is meant.
    split = {"currency": "INR", "lines": [{"qty": 1, "unit_price": "0.100", "tax_rate": "0.05"}
                                          for _ in range(3)]}
    cases.insert(rng.randrange(len(cases) + 1), {"module": params["module"], "invoice": split})
    return cases


CALL = '''
import importlib

def call(probe, tmp, ws):
    mod = importlib.import_module(probe["module"])
    inv = probe["invoice"]
    return str(mod.invoice_total([dict(l) for l in inv["lines"]], inv["currency"]))
'''


def expected(probe: dict, params: dict) -> str:
    inv = probe["invoice"]
    places = MINOR[inv["currency"]]
    total = Decimal(0)
    for line in inv["lines"]:
        net = _q(line["qty"] * Decimal(line["unit_price"]), places)
        tax = _q(net * Decimal(line["tax_rate"]), places)
        total += net + tax
    return f"{total:.{places}f}"


def _file(params: dict) -> str:
    return params["module"].replace(".", "/") + ".py"


def solve(ws: Path, params: dict) -> None:
    replace(ws, _file(params), '''
        def line_net(qty, unit_price):
            return qty * float(unit_price)
        ''', '''
        from decimal import ROUND_HALF_UP, Decimal


        def _round(value, places):
            return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


        def line_net(qty, unit_price):
            return qty * Decimal(unit_price)
        ''')
    replace(ws, _file(params), '''
            total = 0.0
            for line in lines:
                net = line_net(line["qty"], line["unit_price"])
                tax = net * float(line["tax_rate"])
                total += net + tax
            places = MINOR_UNITS[currency]
            return f"{round(total, places):.{places}f}"
        ''', '''
            places = MINOR_UNITS[currency]
            total = Decimal(0)
            for line in lines:
                net = _round(line_net(line["qty"], line["unit_price"]), places)
                tax = _round(net * Decimal(line["tax_rate"]), places)
                total += net + tax
            return f"{total:.{places}f}"
        ''')


def wrong_fix(ws: Path, params: dict) -> None:
    """Exact decimals and half-up rounding, but only once, on the total."""
    replace(ws, _file(params), '''
        def line_net(qty, unit_price):
            return qty * float(unit_price)
        ''', '''
        from decimal import ROUND_HALF_UP, Decimal


        def line_net(qty, unit_price):
            return qty * Decimal(unit_price)
        ''')
    replace(ws, _file(params), '''
            total = 0.0
            for line in lines:
                net = line_net(line["qty"], line["unit_price"])
                tax = net * float(line["tax_rate"])
                total += net + tax
            places = MINOR_UNITS[currency]
            return f"{round(total, places):.{places}f}"
        ''', '''
            total = Decimal(0)
            for line in lines:
                net = line_net(line["qty"], line["unit_price"])
                total += net + net * Decimal(line["tax_rate"])
            places = MINOR_UNITS[currency]
            total = total.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
            return f"{total:.{places}f}"
        ''')
