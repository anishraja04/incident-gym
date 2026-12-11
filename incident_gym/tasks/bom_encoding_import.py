"""CSV reader breaks on byte order marks, UTF-16 files and quoted fields."""

from __future__ import annotations

import base64
import codecs
import csv
import io
import random
from decimal import Decimal
from pathlib import Path

from incident_gym.taskkit import replace, write

ID = "bom-encoding-import"
TITLE = "Regional totals are wrong for files exported from Excel"
CATEGORY = "platform"
DIFFICULTY = "medium"
ENTRY = ("reader", "total_by_region")

PACKAGES = ["csvstats", "exports", "reporting"]
REGIONS = ["North", "South", "East", "West", "North, East", 'Dealer "Prime"', "Zürich",
           "São Paulo"]
NOTES = ["", "ok", "late, paid", "split\ninto two", 'called "twice"', "Grüße"]


def _rows(rng: random.Random) -> list[list[str]]:
    rows = []
    for _ in range(rng.randint(4, 9)):
        rows.append([rng.choice(REGIONS), f"{rng.randint(100, 999999) / 100:.2f}",
                     rng.choice(NOTES)])
    return rows


def _encode(rng: random.Random, rows: list[list[str]], kind: str) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n" if rng.random() < 0.6 else "\n")
    writer.writerow(["region", "amount", "note"])
    writer.writerows(rows)
    text = buf.getvalue()
    if kind == "utf8":
        return text.encode("utf-8")
    if kind == "utf8-bom":
        return codecs.BOM_UTF8 + text.encode("utf-8")
    if kind == "utf16-le":
        return codecs.BOM_UTF16_LE + text.encode("utf-16-le")
    return codecs.BOM_UTF16_BE + text.encode("utf-16-be")


def decode(data: bytes) -> str:
    if data.startswith(codecs.BOM_UTF8):
        return data[3:].decode("utf-8")
    if data.startswith(codecs.BOM_UTF16_LE) or data.startswith(codecs.BOM_UTF16_BE):
        return data.decode("utf-16")
    return data.decode("utf-8")


def build(rng: random.Random, ws: Path) -> dict:
    pkg = rng.choice(PACKAGES)
    write(ws, f"{pkg}/__init__.py", '"""Sales export reports."""\n')
    write(ws, f"{pkg}/reader.py", '''
        """Reads sales exports and totals them by region. File formats are in README.md."""

        from decimal import Decimal


        def load_records(path):
            """Return the rows of an export as a list of dicts keyed by the header."""
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            lines = text.split("\\n")
            header = [h.strip() for h in lines[0].split(",")]
            records = []
            for line in lines[1:]:
                if not line.strip():
                    continue
                records.append(dict(zip(header, line.split(","))))
            return records


        def total_by_region(path):
            """Sum the amount column per region. Returns {region: "1234.50"} sorted by region."""
            totals = {}
            for record in load_records(path):
                region = record.get("region", "").strip()
                totals[region] = totals.get(region, Decimal("0")) + Decimal(record["amount"])
            return {region: f"{value:.2f}" for region, value in sorted(totals.items())}
        ''')
    sample = _rows(rng)
    sample = [[r[0].replace(",", "").replace('"', ""), r[1], ""] for r in sample]
    (ws / "data").mkdir(exist_ok=True)
    (ws / "data" / "web_export.csv").write_bytes(_encode(rng, sample, "utf8"))
    (ws / "data" / "excel_export.csv").write_bytes(_encode(rng, sample, "utf8-bom"))
    write(ws, "tests/test_reader.py", f'''
        import unittest
        from pathlib import Path

        from {pkg}.reader import total_by_region

        DATA = Path(__file__).resolve().parent.parent / "data"


        class ReaderTest(unittest.TestCase):
            def test_web_export(self):
                totals = total_by_region(DATA / "web_export.csv")
                self.assertTrue(totals)
                self.assertNotIn("", totals)


        if __name__ == "__main__":
            unittest.main()
        ''')
    write(ws, "README.md", f"""
        # {pkg}

        Totals sales exports by region. Exports arrive from three places:

        - the web app: UTF-8, `\\n` line endings
        - Excel on Windows, "CSV UTF-8": UTF-8 with a byte order mark, `\\r\\n` line endings
        - Excel "Unicode text" saved as .csv by the finance team: UTF-16 with a byte order mark

        All of them are standard CSV (RFC 4180). Fields can be quoted, and a quoted field can
        contain commas, double quotes and line breaks. Columns: region, amount, note.

        `data/web_export.csv` and `data/excel_export.csv` hold the same sales.

        Run the tests with `python -m unittest discover -s tests`
        """)
    symptom = rng.choice([
        "The regional report is wrong when finance uploads a file straight from Excel. The "
        "same sales from the web app come out right. data/web_export.csv and "
        "data/excel_export.csv contain identical rows but give different totals.",
        "Our sales by region report shows one region with everything in it, and sometimes "
        "crashes, but only for files exported from Excel. Web app exports are fine. See the "
        "two files in data/.",
    ])
    return {"symptom": symptom, "module": f"{pkg}.reader"}


def probes(rng: random.Random, params: dict) -> list[dict]:
    kinds = ["utf8-bom", "utf16-le", "utf8", "utf16-be", "utf8-bom", "utf8", "utf16-le",
             "utf8-bom"]
    return [{"module": params["module"],
             "data": base64.b64encode(_encode(rng, _rows(rng), k)).decode()} for k in kinds]


CALL = '''
import base64
import importlib
from pathlib import Path

def call(probe, tmp, ws):
    path = Path(tmp) / "export.csv"
    path.write_bytes(base64.b64decode(probe["data"]))
    mod = importlib.import_module(probe["module"])
    return {str(k): str(v) for k, v in mod.total_by_region(path).items()}
'''


def expected(probe: dict, params: dict) -> dict:
    text = decode(base64.b64decode(probe["data"]))
    totals: dict[str, Decimal] = {}
    for rec in csv.DictReader(io.StringIO(text, newline="")):
        region = rec["region"].strip()
        totals[region] = totals.get(region, Decimal(0)) + Decimal(rec["amount"])
    return {k: f"{v:.2f}" for k, v in sorted(totals.items())}


def _file(params: dict) -> str:
    return params["module"].replace(".", "/") + ".py"


def solve(ws: Path, params: dict) -> None:
    replace(ws, _file(params), '''
        def load_records(path):
            """Return the rows of an export as a list of dicts keyed by the header."""
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            lines = text.split("\\n")
            header = [h.strip() for h in lines[0].split(",")]
            records = []
            for line in lines[1:]:
                if not line.strip():
                    continue
                records.append(dict(zip(header, line.split(","))))
            return records
        ''', '''
        import codecs
        import csv
        import io


        def _decode(data):
            if data.startswith(codecs.BOM_UTF8):
                return data[len(codecs.BOM_UTF8):].decode("utf-8")
            if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
                return data.decode("utf-16")
            return data.decode("utf-8")


        def load_records(path):
            """Return the rows of an export as a list of dicts keyed by the header."""
            with open(path, "rb") as fh:
                text = _decode(fh.read())
            reader = csv.DictReader(io.StringIO(text, newline=""))
            reader.fieldnames = [name.strip() for name in reader.fieldnames]
            return list(reader)
        ''')


def wrong_fix(ws: Path, params: dict) -> None:
    replace(ws, _file(params), 'with open(path, encoding="utf-8") as fh:',
            'with open(path, encoding="utf-8-sig") as fh:')
