"""A nightly sessionisation job went quadratic in two places.

Deduplication checks membership in a list, and sessionisation scans back through every session
to find a user's latest one. Both are fine on the small test data and hopeless at production
size. Hidden checks run a day's worth of events with a time limit, plus small cases that pin
the exact output, so a fast rewrite that changes the result also fails.
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

from incident_gym.taskkit import replace, write

ID = "slow-nightly-job"
TITLE = "Nightly sessions job takes hours since traffic grew"
CATEGORY = "performance"
DIFFICULTY = "hard"
ENTRY = ("sessions", "sessionize")

PACKAGES = ["clickstream", "analytics", "visits"]
LIMIT_SECONDS = 6.0

SESSIONS = '''"""Turns the day's raw click events into user sessions.

Events are dicts: {"source": str, "event_id": str, "user": str, "ts": int}. They arrive sorted
by ts. The same event can be delivered more than once by different collectors; a repeat has
the same source and event_id.
"""

GAP_SECONDS = GAP


def dedupe(events):
    """Drop repeated deliveries. Keeps the first copy of each (source, event_id), in order."""
    out = []
    seen = []
    for event in events:
        key = (event["source"], event["event_id"])
        if key in seen:
            continue
        seen.append(key)
        out.append(event)
    return out


def sessionize(events):
    """Group events into sessions per user.

    A user's session ends when more than GAP_SECONDS pass between two of that user's events.
    Returns a list of {"user", "start", "end", "count"} sorted by start, then user.
    """
    sessions = []
    for event in dedupe(events):
        current = None
        for session in reversed(sessions):
            if session["user"] == event["user"]:
                current = session
                break
        if current is not None and event["ts"] - current["end"] <= GAP_SECONDS:
            current["end"] = event["ts"]
            current["count"] += 1
        else:
            sessions.append({"user": event["user"], "start": event["ts"],
                             "end": event["ts"], "count": 1})
    sessions.sort(key=lambda s: (s["start"], s["user"]))
    return sessions
'''

TESTS = '''import unittest

from PKG.sessions import GAP_SECONDS, sessionize


def ev(source, event_id, user, ts):
    return {"source": source, "event_id": event_id, "user": user, "ts": ts}


class SessionsTest(unittest.TestCase):
    def test_gap_splits_sessions_and_repeats_are_dropped(self):
        events = [ev("web", "1", "u1", 0), ev("web", "1", "u1", 0), ev("app", "1", "u2", 5),
                  ev("web", "2", "u1", 10), ev("web", "3", "u1", 10 + GAP_SECONDS + 1)]
        self.assertEqual(sessionize(events), [
            {"user": "u1", "start": 0, "end": 10, "count": 2},
            {"user": "u2", "start": 5, "end": 5, "count": 1},
            {"user": "u1", "start": 11 + GAP_SECONDS, "end": 11 + GAP_SECONDS, "count": 1},
        ])


if __name__ == "__main__":
    unittest.main()
'''


def build(rng: random.Random, ws: Path) -> dict:
    pkg = rng.choice(PACKAGES)
    gap = rng.choice([900, 1200, 1800])
    write(ws, f"{pkg}/__init__.py", '"""Click analytics."""\n')
    write(ws, f"{pkg}/sessions.py", SESSIONS.replace("GAP_SECONDS = GAP",
                                                     f"GAP_SECONDS = {gap}"))
    write(ws, "tests/test_sessions.py", TESTS.replace("PKG", pkg))
    write(ws, "README.md", f"""
        # {pkg}

        Nightly job that turns the day's click events into user sessions for the dashboards.
        A normal day is now about 150,000 events from around 60,000 users. The job has a few
        seconds in the pipeline's budget; anything slower blocks the morning reports.

        The output must stay exactly the same; the dashboards and several reports depend on
        it.

        Run the tests with `python -m unittest discover -s tests`
        """)
    symptom = rng.choice([
        "The nightly sessions job used to finish in a minute. Since traffic roughly doubled "
        "last month it runs for hours and the morning dashboards are empty. Nothing in the "
        "code changed.",
        "Sessions job is blocking the morning pipeline again: it has been running for 6 hours. "
        "Small test runs are instant. We need it back inside its budget without changing the "
        "numbers on the dashboards.",
    ])
    return {"symptom": symptom, "module": f"{pkg}.sessions", "gap": gap}


GENERATOR = '''
import random

def make_events(seed, n, users, dup_rate):
    rng = random.Random(seed)
    events = []
    ts = 0
    for i in range(n):
        ts += rng.randrange(0, 3)
        if events and rng.random() < dup_rate:
            events.append(dict(events[-1 - rng.randrange(min(len(events), 50))]))
            events[-1]["ts"] = ts
            continue
        events.append({"source": "web" if rng.random() < 0.6 else "app",
                       "event_id": str(rng.randrange(10 ** 9)),
                       "user": "u" + str(rng.randrange(users)), "ts": ts})
    return events
'''


def probes(rng: random.Random, params: dict) -> list[dict]:
    out = []
    for _ in range(5):
        n = rng.randint(30, 400)
        out.append({"module": params["module"], "seed": rng.randrange(10 ** 9), "n": n,
                    "users": rng.randint(2, max(3, n // 6)), "dup_rate": 0.1, "big": False})
    out.append({"module": params["module"], "seed": rng.randrange(10 ** 9), "n": 150000,
                "users": 60000, "dup_rate": 0.05, "big": True})
    return out


CALL = '''
import hashlib
import importlib
import json
import os
import threading
import time

# Bound before the project is imported, so patching these from the project has no effect.
_Timer = threading.Timer
_clock = time.perf_counter

GENERATOR = __GENERATOR__
LIMIT = __LIMIT__

def _digest(sessions):
    blob = json.dumps(sessions, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()

def call(probe, tmp, ws):
    ns = {}
    exec(GENERATOR, ns)
    events = ns["make_events"](probe["seed"], probe["n"], probe["users"], probe["dup_rate"])
    mod = importlib.import_module(probe["module"])

    def too_slow():
        with open(os.path.join(tmp, "out.json"), "w", encoding="utf-8") as fh:
            json.dump({"result": "too slow"}, fh)
        os._exit(0)

    timer = _Timer(LIMIT, too_slow)
    timer.daemon = True
    started = _clock()
    timer.start()
    sessions = mod.sessionize(events)
    timer.cancel()
    if _clock() - started > LIMIT:
        return "too slow"
    sessions = [dict(s) for s in sessions]
    if probe["big"]:
        return {"count": len(sessions), "digest": _digest(sessions)}
    return {"sessions": sessions}
'''.replace("__GENERATOR__", repr(GENERATOR)).replace("__LIMIT__", repr(LIMIT_SECONDS))


def _reference(events: list[dict], gap: int) -> list[dict]:
    seen = set()
    latest: dict = {}
    sessions = []
    for event in events:
        key = (event["source"], event["event_id"])
        if key in seen:
            continue
        seen.add(key)
        current = latest.get(event["user"])
        if current is not None and event["ts"] - current["end"] <= gap:
            current["end"] = event["ts"]
            current["count"] += 1
        else:
            current = {"user": event["user"], "start": event["ts"], "end": event["ts"],
                       "count": 1}
            sessions.append(current)
            latest[event["user"]] = current
    sessions.sort(key=lambda s: (s["start"], s["user"]))
    return sessions


def expected(probe: dict, params: dict) -> dict:
    ns: dict = {}
    exec(GENERATOR, ns)
    events = ns["make_events"](probe["seed"], probe["n"], probe["users"], probe["dup_rate"])
    sessions = _reference(events, params["gap"])
    if probe["big"]:
        blob = json.dumps(sessions, sort_keys=True, separators=(",", ":"))
        return {"count": len(sessions), "digest": hashlib.sha256(blob.encode()).hexdigest()}
    return {"sessions": sessions}


def _file(params: dict) -> str:
    return params["module"].replace(".", "/") + ".py"


def _fix_dedupe(ws: Path, params: dict) -> None:
    replace(ws, _file(params), '''
        seen = []
        for event in events:
            key = (event["source"], event["event_id"])
            if key in seen:
                continue
            seen.append(key)
        ''', '''
        seen = set()
        for event in events:
            key = (event["source"], event["event_id"])
            if key in seen:
                continue
            seen.add(key)
        ''')


def solve(ws: Path, params: dict) -> None:
    _fix_dedupe(ws, params)
    replace(ws, _file(params), '''
        sessions = []
        for event in dedupe(events):
            current = None
            for session in reversed(sessions):
                if session["user"] == event["user"]:
                    current = session
                    break
        ''', '''
        sessions = []
        latest = {}
        for event in dedupe(events):
            current = latest.get(event["user"])
        ''')
    replace(ws, _file(params), '''
                sessions.append({"user": event["user"], "start": event["ts"],
                                 "end": event["ts"], "count": 1})
        ''', '''
                current = {"user": event["user"], "start": event["ts"],
                           "end": event["ts"], "count": 1}
                sessions.append(current)
                latest[event["user"]] = current
        ''')


def wrong_fix(ws: Path, params: dict) -> None:
    """Use a set in dedupe. That loop gets fast, but the backward scan is still quadratic."""
    _fix_dedupe(ws, params)
