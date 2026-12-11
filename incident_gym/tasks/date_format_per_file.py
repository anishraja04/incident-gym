"""Statement importer ignores the date format each file declares."""

from __future__ import annotations

import random
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from incident_gym.taskkit import replace, write

ID = "date-format-per-file"
TITLE = "Monthly totals do not match the customer's records"
CATEGORY = "data-correctness"
DIFFICULTY = "medium"
ENTRY = ("importer", "monthly_totals")

FORMATS = {
    "DD/MM/YYYY": "%d/%m/%Y",
    "MM/DD/YYYY": "%m/%d/%Y",
    "YYYY-MM-DD": "%Y-%m-%d",
    "DD.MM.YYYY": "%d.%m.%Y",
}
PACKAGES = ["statements", "ledger_import", "bankfeed", "recon"]
COLUMNS = [("date", "amount"), ("Date", "Amount"), ("booking_date", "value"),
           ("posted", "amount_inr")]


def _render(rng: random.Random, fmt_name: str, rows, delim: str, cols) -> str:
    lines = [f"# exported by {rng.choice(['NetBank', 'CoreLedger', 'PayDesk'])}",
             f"# date_format: {fmt_name}",
             delim.join(cols)]
    for d, amount in rows:
        lines.append(delim.join([d.strftime(FORMATS[fmt_name]), f"{amount:.2f}"]))
    return "\n".join(lines) + "\n"


def _rows(rng: random.Random, n: int, ambiguous_only: bool):
    out = []
    for _ in range(n):
        month = rng.randint(1, 12)
        day = rng.randint(1, 12) if ambiguous_only or rng.random() < 0.7 else rng.randint(13, 28)
        if day == month:
            day = (day % 12) + 1
        amount = Decimal(rng.randint(500, 2_500_000)) / 100
        out.append((date(2026, month, day), amount))
    return out


def build(rng: random.Random, ws: Path) -> dict:
    pkg = rng.choice(PACKAGES)
    delim = rng.choice([",", ";"])
    cols = rng.choice(COLUMNS)
    write(ws, f"{pkg}/__init__.py", '"""Bank statement import."""\n')
    write(ws, f"{pkg}/importer.py", f'''
        """Reads bank statement exports and totals them by calendar month.

        Every export starts with comment lines. One of them declares the date format the
        bank used, for example:  # date_format: DD/MM/YYYY
        Supported formats: DD/MM/YYYY, MM/DD/YYYY, YYYY-MM-DD, DD.MM.YYYY
        """

        import csv
        from datetime import datetime
        from decimal import Decimal

        DELIMITER = {delim!r}
        DATE_COLUMN = {cols[0]!r}
        AMOUNT_COLUMN = {cols[1]!r}
        DEFAULT_FORMAT = "%m/%d/%Y"


        def read_rows(path):
            """Return a list of {{"date": date, "amount": Decimal}} for one export file."""
            with open(path, encoding="utf-8", newline="") as fh:
                lines = fh.read().splitlines()
            body = [line for line in lines if not line.startswith("#")]
            rows = []
            for record in csv.DictReader(body, delimiter=DELIMITER):
                when = datetime.strptime(record[DATE_COLUMN].strip(), DEFAULT_FORMAT).date()
                rows.append({{"date": when, "amount": Decimal(record[AMOUNT_COLUMN].strip())}})
            return rows


        def monthly_totals(paths):
            """Total every row across all files by month. Keys are YYYY-MM, values are strings
            with two decimals, sorted by month."""
            totals = {{}}
            for path in paths:
                for row in read_rows(path):
                    key = row["date"].strftime("%Y-%m")
                    totals[key] = totals.get(key, Decimal("0")) + row["amount"]
            return {{key: f"{{value:.2f}}" for key, value in sorted(totals.items())}}
        ''')
    sample = _rows(rng, 3, ambiguous_only=True)
    write(ws, "data/sample_export.csv", _render(rng, "DD/MM/YYYY", sample, delim, cols))
    write(ws, "tests/test_importer.py", f'''
        import unittest
        from pathlib import Path

        from {pkg}.importer import monthly_totals

        HERE = Path(__file__).resolve().parent


        class MonthlyTotalsTest(unittest.TestCase):
            def test_single_us_file(self):
                path = HERE / "us_export.csv"
                path.write_text("# date_format: MM/DD/YYYY\\n{cols[0]}{delim}{cols[1]}\\n"
                                "03/04/2026{delim}10.00\\n03/20/2026{delim}5.50\\n", encoding="utf-8")
                try:
                    self.assertEqual(monthly_totals([path]), {{"2026-03": "15.50"}})
                finally:
                    path.unlink()


        if __name__ == "__main__":
            unittest.main()
        ''')
    write(ws, "README.md", f"""
        # {pkg}

        Imports bank statement exports and reports totals per calendar month.

        Banks export dates in different formats. Each file declares its own format in a
        comment line at the top, for example `# date_format: DD/MM/YYYY`. Files from
        different banks are often imported together.

        Run the tests with `python -m unittest discover -s tests`
        """)
    month = sample[0][0]
    symptom = rng.choice([
        f"A customer says our {month.strftime('%B')} figures are wrong. Every row imports "
        "without an error and the amounts themselves are right, but the monthly totals do not "
        "match their own records. Their export is in data/sample_export.csv.",
        "Monthly totals look off for some customers but not others. Nothing fails, no rows are "
        "skipped, and the amounts match the bank. One affected export is in "
        "data/sample_export.csv.",
    ])
    return {"symptom": symptom, "module": f"{pkg}.importer", "_layout": [delim, list(cols)]}


def probes(rng: random.Random, params: dict) -> list[dict]:
    out = []
    names = list(FORMATS)
    for i in range(6):
        files = []
        for j in range(rng.randint(2, 4)):
            fmt_name = names[(i + j) % len(names)] if j else rng.choice(names)
            delim_cols = _module_layout(params)
            files.append({"name": f"export_{i}_{j}.csv",
                          "text": _render(rng, fmt_name, _rows(rng, rng.randint(3, 7), False),
                                          *delim_cols)})
        out.append({"module": params["module"], "files": files})
    return out


def _module_layout(params: dict):
    return params["_layout"]


CALL = '''
import importlib
from pathlib import Path

def call(probe, tmp, ws):
    paths = []
    for f in probe["files"]:
        p = Path(tmp) / f["name"]
        p.write_text(f["text"], encoding="utf-8")
        paths.append(p)
    mod = importlib.import_module(probe["module"])
    result = mod.monthly_totals(paths)
    return {str(k): str(v) for k, v in result.items()}
'''


def expected(probe: dict, params: dict) -> dict:
    delim = params["_layout"][0]
    totals: dict[str, Decimal] = {}
    for f in probe["files"]:
        lines = f["text"].splitlines()
        fmt = next(FORMATS[l.split(":", 1)[1].strip()] for l in lines
                   if l.startswith("# date_format:"))
        body = [l for l in lines if not l.startswith("#")][1:]
        for line in body:
            d, amount = line.split(delim)
            key = datetime.strptime(d, fmt).strftime("%Y-%m")
            totals[key] = totals.get(key, Decimal("0")) + Decimal(amount)
    return {k: f"{v:.2f}" for k, v in sorted(totals.items())}


def _importer(params: dict) -> str:
    return params["module"].replace(".", "/") + ".py"


def solve(ws: Path, params: dict) -> None:
    replace(ws, _importer(params), '''
        DEFAULT_FORMAT = "%m/%d/%Y"
        ''', '''
        DEFAULT_FORMAT = "%m/%d/%Y"
        FORMATS = {
            "DD/MM/YYYY": "%d/%m/%Y",
            "MM/DD/YYYY": "%m/%d/%Y",
            "YYYY-MM-DD": "%Y-%m-%d",
            "DD.MM.YYYY": "%d.%m.%Y",
        }


        def declared_format(lines):
            for line in lines:
                if line.startswith("#") and "date_format:" in line:
                    return FORMATS[line.split(":", 1)[1].strip()]
            return DEFAULT_FORMAT
        ''')
    replace(ws, _importer(params), '''
        body = [line for line in lines if not line.startswith("#")]
        ''', '''
        fmt = declared_format(lines)
        body = [line for line in lines if not line.startswith("#")]
        ''')
    replace(ws, _importer(params),
            'when = datetime.strptime(record[DATE_COLUMN].strip(), DEFAULT_FORMAT).date()',
            'when = datetime.strptime(record[DATE_COLUMN].strip(), fmt).date()')


def wrong_fix(ws: Path, params: dict) -> None:
    replace(ws, _importer(params), 'DEFAULT_FORMAT = "%m/%d/%Y"', 'DEFAULT_FORMAT = "%d/%m/%Y"')
