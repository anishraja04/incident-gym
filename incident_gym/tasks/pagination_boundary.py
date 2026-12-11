"""Sync repeats the first page and stops early on short pages."""

from __future__ import annotations

import random
from pathlib import Path

from incident_gym.taskkit import replace, write

ID = "pagination-boundary"
TITLE = "Contact sync has duplicates and missing contacts"
CATEGORY = "integration"
DIFFICULTY = "medium"
ENTRY = ("client", "fetch_all")

PACKAGES = ["crmsync", "contacts", "directory"]

API = '''
def GraderApi(records):
    """The records live in this closure, so the client can only reach them by paging."""
    state = {"calls": 0}

    class Api:
        __slots__ = ()

        def list_contacts(self, page, per_page):
            state["calls"] += 1
            if state["calls"] > 500:
                raise RuntimeError("too many requests")
            page = max(1, int(page))
            start = (page - 1) * per_page
            chunk = records[start:start + per_page]
            items = [{"id": r["id"], "name": r["name"]} for r in chunk if not r["archived"]]
            return {"items": items, "has_more": start + per_page < len(records)}

    return Api()
'''


def build(rng: random.Random, ws: Path) -> dict:
    pkg = rng.choice(PACKAGES)
    write(ws, f"{pkg}/__init__.py", '"""CRM contact sync."""\n')
    write(ws, f"{pkg}/api.py", '''
        """In-memory CRM API used by the tests. Behaves like the real one.

        list_contacts(page, per_page) -> {"items": [...], "has_more": bool}

        Pages are numbered from 1. For historical reasons page 0 (or below) returns page 1.
        Archived contacts are removed from a page after paging, so a page can hold fewer than
        per_page items even when more pages follow. has_more is the only reliable signal that
        another page exists.
        """


        class FakeApi:
            def __init__(self, records):
                self.records = records

            def list_contacts(self, page, per_page):
                page = max(1, page)
                start = (page - 1) * per_page
                chunk = self.records[start:start + per_page]
                items = [{"id": r["id"], "name": r["name"]} for r in chunk
                         if not r.get("archived")]
                return {"items": items, "has_more": start + per_page < len(self.records)}
        ''')
    write(ws, f"{pkg}/client.py", '''
        """Pulls every contact from the CRM."""


        def fetch_all(api, per_page=50):
            """Return every active contact, in API order, each exactly once."""
            contacts = []
            page = 0
            while True:
                response = api.list_contacts(page=page, per_page=per_page)
                contacts.extend(response["items"])
                if len(response["items"]) < per_page:
                    break
                page += 1
            return contacts
        ''')
    default_page = rng.choice([25, 50, 100, 200])
    replace(ws, f"{pkg}/client.py", "def fetch_all(api, per_page=50):",
            f"def fetch_all(api, per_page={default_page}):")
    write(ws, "tests/test_client.py", f'''
        import unittest

        from {pkg}.api import FakeApi
        from {pkg}.client import fetch_all


        class FetchTest(unittest.TestCase):
            def test_small_account(self):
                records = [{{"id": i, "name": f"c{{i}}"}} for i in range(3)]
                self.assertEqual([c["id"] for c in fetch_all(FakeApi(records), per_page=10)],
                                 [0, 1, 2])


        if __name__ == "__main__":
            unittest.main()
        ''')
    write(ws, "README.md", f"""
        # {pkg}

        Nightly sync of contacts from the CRM into our database. See `api.py` for how the
        CRM's paging works.

        Run the tests with `python -m unittest discover -s tests`
        """)
    symptom = rng.choice([
        "Big customers say their synced contact list has the first few dozen contacts twice "
        "and is missing people further down. Small accounts look fine.",
        "Contact counts after the nightly sync do not match the CRM for larger accounts. Some "
        "contacts show up twice and some never arrive at all.",
    ])
    return {"symptom": symptom, "module": f"{pkg}.client"}


def probes(rng: random.Random, params: dict) -> list[dict]:
    out = []
    for i in range(7):
        per_page = rng.choice([5, 10, 20])
        n = per_page * rng.randint(2, 5) + (0 if i % 3 == 0 else rng.randint(1, per_page - 1))
        records = [{"id": 1000 + k, "name": f"contact-{rng.randint(0, 99999)}",
                    "archived": rng.random() < (0.0 if i == 1 else 0.25)} for k in range(n)]
        out.append({"module": params["module"], "records": records, "per_page": per_page})
    return out


CALL = '''
import importlib

API = __API__

def call(probe, tmp, ws):
    mod = importlib.import_module(probe["module"])
    ns = {}
    exec(API, ns)
    api = ns["GraderApi"](probe["records"])
    return [c["id"] for c in mod.fetch_all(api, per_page=probe["per_page"])]
'''.replace("__API__", repr(API))


def expected(probe: dict, params: dict) -> list:
    return [r["id"] for r in probe["records"] if not r["archived"]]


def _file(params: dict) -> str:
    return params["module"].replace(".", "/") + ".py"


def solve(ws: Path, params: dict) -> None:
    replace(ws, _file(params), '''
            page = 0
            while True:
                response = api.list_contacts(page=page, per_page=per_page)
                contacts.extend(response["items"])
                if len(response["items"]) < per_page:
                    break
                page += 1
        ''', '''
            page = 1
            while True:
                response = api.list_contacts(page=page, per_page=per_page)
                contacts.extend(response["items"])
                if not response["has_more"]:
                    break
                page += 1
        ''')


def wrong_fix(ws: Path, params: dict) -> None:
    """Start at page 1. The duplicates go away; contacts after a short page are still lost."""
    replace(ws, _file(params), "page = 0", "page = 1")
