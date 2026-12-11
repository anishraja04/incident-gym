"""Keyset pagination on a timestamp alone skips events that share a second.

The feed pages newest first and uses the last timestamp of a page as the cursor. Bulk imports
write hundreds of events with the same timestamp, so every event that shares a second with the
last one on a page is skipped. The obvious fix, `<=` instead of `<`, repeats events and loops
forever once more events share a second than fit on a page. Switching to an offset repeats
events when new ones arrive between pages. The fix that holds is a compound (ts, id) cursor,
and it must still accept the plain-number cursors the previous release handed out.
"""

from __future__ import annotations

import random
from pathlib import Path

from incident_gym.taskkit import replace, write

ID = "cursor-pagination-ties"
TITLE = "Export misses events after a bulk import"
CATEGORY = "data-consistency"
DIFFICULTY = "expert"
ENTRY = ("api", "list_events")

PACKAGES = ["feed", "activity", "timeline"]

STORE = '''"""Event table. The production table behaves the same way."""


class EventStore:
    def __init__(self, events=None):
        self.events = [dict(e) for e in (events or [])]

    def add(self, event):
        """New events always have a ts at least as recent as every event already stored."""
        self.events.append(dict(event))

    def all(self):
        return [dict(e) for e in self.events]
'''

API = '''"""Public feed API used by the mobile apps and the nightly export.

list_events(store, cursor=None, limit=50) -> {"items": [...], "next_cursor": str or None}

Events are dicts with "id" (unique int), "ts" (int, Unix seconds) and "kind". They come newest
first: highest ts first, and for equal ts the highest id first. next_cursor is None when there
are no more events. limit is between 1 and 200.

What clients rely on:

- Cursors are opaque strings. Clients pass back exactly what they were given.
- Paging from the first page to the end returns every event that existed when the first page
  was requested, each exactly once, in the order above. Events added while a client is paging
  may show up or not, but no event may show up twice.
- Many events can share one ts. A bulk import writes hundreds with the same second.
- The previous release handed out cursors that are plain numbers, for example "1767225600",
  meaning "events with ts strictly below this". The mobile apps keep a cursor for up to a day,
  so these must keep working, with that meaning, alongside whatever the current release uses.
"""


def _newest_first(events):
    return sorted(events, key=lambda e: (e["ts"], e["id"]), reverse=True)


def list_events(store, cursor=None, limit=50):
    events = _newest_first(store.all())
    if cursor is not None:
        events = [e for e in events if e["ts"] < int(cursor)]
    page = events[:limit]
    more = len(events) > limit
    next_cursor = str(page[-1]["ts"]) if page and more else None
    return {"items": page, "next_cursor": next_cursor}
'''

TESTS = '''import unittest

from PKG.api import list_events
from PKG.store import EventStore


def make(n, start=1767225600):
    return EventStore([{"id": i, "ts": start + i * 7, "kind": "view"} for i in range(n)])


class ListEventsTest(unittest.TestCase):
    def test_newest_first(self):
        page = list_events(make(5), limit=10)
        self.assertEqual([e["id"] for e in page["items"]], [4, 3, 2, 1, 0])
        self.assertIsNone(page["next_cursor"])

    def test_pages_cover_everything(self):
        store, seen, cursor = make(23), [], None
        while True:
            page = list_events(store, cursor=cursor, limit=5)
            seen += [e["id"] for e in page["items"]]
            cursor = page["next_cursor"]
            if cursor is None:
                break
        self.assertEqual(seen, list(range(22, -1, -1)))


if __name__ == "__main__":
    unittest.main()
'''


def build(rng: random.Random, ws: Path) -> dict:
    pkg = rng.choice(PACKAGES)
    write(ws, f"{pkg}/__init__.py", '"""Activity feed."""\n')
    write(ws, f"{pkg}/store.py", STORE)
    write(ws, f"{pkg}/api.py", API)
    write(ws, "tests/test_api.py", TESTS.replace("PKG", pkg))
    customer = rng.choice(["Northwind", "Acme Retail", "Blue Harbor", "Kite Labs"])
    count = rng.choice([180, 240, 312, 450])
    write(ws, "README.md", f"""
        # {pkg}

        The activity feed behind the mobile apps and the nightly export. The export pages
        through `list_events` from the first page until `next_cursor` is None. The rules
        clients rely on are in the docstring of `{pkg}/api.py`.

        Run the tests with `python -m unittest discover -s tests`
        """)
    symptom = rng.choice([
        f"{customer} bulk-imported {count} events yesterday and the nightly export only has a "
        f"handful of them. Older events from the same day are all there. The app's feed "
        f"looks fine on the first screen.",
        f"After {customer}'s bulk import the export is short by most of the imported events. "
        f"Nothing errors. We are also about to ship the new app version, which will keep "
        f"using whatever cursor format the API returns.",
    ])
    return {"symptom": symptom, "module": f"{pkg}.api"}


def _events(rng: random.Random, n: int, ties: bool) -> list[dict]:
    base = 1767225600 + rng.randint(0, 10_000)
    ts, out = base, []
    ids = rng.sample(range(1, 50_000), n)
    i = 0
    while i < n:
        group = rng.randint(8, 40) if ties and rng.random() < 0.5 else rng.randint(1, 3)
        for _ in range(min(group, n - i)):
            out.append({"id": ids[i], "ts": ts, "kind": rng.choice(["view", "like", "share"])})
            i += 1
        ts += rng.randint(1, 90)
    return out


def probes(rng: random.Random, params: dict) -> list[dict]:
    out = []
    for kind in ["walk", "walk_inserts", "walk_inserts", "walk", "old_cursor", "old_cursor",
                 "walk_inserts", "empty"]:
        n = 0 if kind == "empty" else rng.randint(40, 160)
        events = _events(rng, n, ties=True)
        limit = rng.choice([3, 5, 7, 10, 25])
        probe = {"module": params["module"], "kind": kind, "events": events, "limit": limit}
        if kind == "walk_inserts":
            probe["inserts"] = [rng.randint(0, 6) for _ in range(60)]
            probe["insert_kind"] = rng.choice(["same_second", "newer"])
        if kind == "old_cursor":
            stamps = sorted({e["ts"] for e in events})
            probe["cursor"] = str(rng.choice(stamps[len(stamps) // 3:]))
        out.append(probe)
    return out


CALL = '''
import importlib


class GraderStore:
    def __init__(self, events):
        self.events = [dict(e) for e in events]

    def add(self, event):
        self.events.append(dict(event))

    def all(self):
        return [dict(e) for e in self.events]


def call(probe, tmp, ws):
    mod = importlib.import_module(probe["module"])
    store = GraderStore(probe["events"])
    original = {e["id"] for e in probe["events"]}
    cursor = probe.get("cursor")
    seen, sizes, pages = [], [], 0
    next_id = 60_000
    while pages < 400:
        page = mod.list_events(store, cursor=cursor, limit=probe["limit"])
        pages += 1
        items = list(page["items"])
        sizes.append(len(items))
        seen += [(e["id"], e["ts"]) for e in items]
        cursor = page["next_cursor"]
        if cursor is None:
            break
        for _ in range((probe.get("inserts") or [0] * 400)[pages - 1]):
            top = max(e["ts"] for e in store.events)
            ts = top if probe.get("insert_kind") == "same_second" else top + 5
            store.add({"id": next_id, "ts": ts, "kind": "view"})
            next_id += 1
    ids = [i for i, _ in seen]
    if probe["kind"] == "old_cursor":
        return {"ids": ids, "finished": cursor is None}
    keys = [(ts, i) for i, ts in seen]
    return {
        "finished": cursor is None,
        "no_duplicates": len(ids) == len(set(ids)),
        "all_original_events": original <= set(ids),
        "newest_first": all(a > b for a, b in zip(keys, keys[1:])),
        "pages_within_limit": all(s <= probe["limit"] for s in sizes),
    }
'''


def expected(probe: dict, params: dict) -> dict:
    if probe["kind"] == "old_cursor":
        bound = int(probe["cursor"])
        rows = sorted((e for e in probe["events"] if e["ts"] < bound),
                      key=lambda e: (e["ts"], e["id"]), reverse=True)
        return {"ids": [e["id"] for e in rows], "finished": True}
    return {"finished": True, "no_duplicates": True, "all_original_events": True,
            "newest_first": True, "pages_within_limit": True}


def _file(params: dict) -> str:
    return params["module"].replace(".", "/") + ".py"


def solve(ws: Path, params: dict) -> None:
    replace(ws, _file(params), '''
        def list_events(store, cursor=None, limit=50):
            events = _newest_first(store.all())
            if cursor is not None:
                events = [e for e in events if e["ts"] < int(cursor)]
            page = events[:limit]
            more = len(events) > limit
            next_cursor = str(page[-1]["ts"]) if page and more else None
            return {"items": page, "next_cursor": next_cursor}
        ''', '''
        def _after(cursor):
            """Return a test for events that come after the cursor in feed order."""
            if ":" in cursor:
                ts, ident = (int(x) for x in cursor.split(":", 1))
                return lambda e: (e["ts"], e["id"]) < (ts, ident)
            bound = int(cursor)  # cursor from the previous release
            return lambda e: e["ts"] < bound


        def list_events(store, cursor=None, limit=50):
            events = _newest_first(store.all())
            if cursor is not None:
                keep = _after(cursor)
                events = [e for e in events if keep(e)]
            page = events[:limit]
            more = len(events) > limit
            next_cursor = f"{page[-1]['ts']}:{page[-1]['id']}" if page and more else None
            return {"items": page, "next_cursor": next_cursor}
        ''')


def wrong_fix(ws: Path, params: dict) -> None:
    """Use <= so tied events are not skipped. They now repeat, and a long tie loops forever."""
    replace(ws, _file(params), '''
        events = [e for e in events if e["ts"] < int(cursor)]
        ''', '''
        events = [e for e in events if e["ts"] <= int(cursor)]
        ''')
