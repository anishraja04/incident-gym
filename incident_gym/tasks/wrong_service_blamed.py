"""The report blames the daily report, but the cause is a shared timestamp parser.

shared/timeutil.parse_ts drops the UTC offset. The daily report puts events on the wrong day,
which is what users notice. The SLA checker uses the same parser and quietly computes wrong
durations when a ticket is opened and closed in different offsets. Patching the report alone
leaves the SLA checker wrong, and the hidden checks cover both.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from incident_gym.taskkit import replace, write

ID = "wrong-service-blamed"
TITLE = "Daily report puts late orders on the wrong day"
CATEGORY = "distributed"
DIFFICULTY = "hard"
ENTRY = ("daily", "daily_counts")

TIMEUTIL = '''"""The one place where timestamps from partner systems are parsed.

Partners send ISO 8601 timestamps with a UTC offset, in any of these forms:

    2026-03-01T22:15:00+05:30
    2026-03-01T22:15:00Z
    2026-03-01 22:15:00-04:00      (space instead of T)
    2026-03-01T22:15:00+0530       (offset without a colon)

parse_ts returns a timezone-aware datetime in UTC.
"""

from datetime import datetime, timezone


def parse_ts(text):
    return datetime.strptime(text[:19].replace(" ", "T"), "%Y-%m-%dT%H:%M:%S").replace(
        tzinfo=timezone.utc)
'''

DAILY = '''"""Daily order counts for the operations dashboard. Days are UTC calendar days."""

from collections import Counter

from shared.timeutil import parse_ts


def daily_counts(events):
    """events: dicts with "ts" (partner timestamp string). Returns {"YYYY-MM-DD": count}."""
    counts = Counter(parse_ts(e["ts"]).date().isoformat() for e in events)
    return dict(sorted(counts.items()))
'''

SLA = '''"""SLA checks for support tickets.

A ticket breaches its SLA when it was resolved more than limit_minutes after it was opened.
Tickets are opened and resolved by agents in different countries, so the two timestamps can
carry different offsets.
"""

from shared.timeutil import parse_ts


def breaches(tickets, limit_minutes):
    """tickets: dicts with "id", "opened", "resolved". Returns the ids that breached, in
    input order."""
    out = []
    for ticket in tickets:
        took = parse_ts(ticket["resolved"]) - parse_ts(ticket["opened"])
        if took.total_seconds() > limit_minutes * 60:
            out.append(ticket["id"])
    return out
'''

TESTS = '''import unittest

from reports.daily import daily_counts
from support.sla import breaches


class ReportTest(unittest.TestCase):
    def test_counts_per_day(self):
        events = [{"ts": "2026-03-01T10:00:00Z"}, {"ts": "2026-03-01T11:00:00Z"},
                  {"ts": "2026-03-02T09:00:00Z"}]
        self.assertEqual(daily_counts(events), {"2026-03-01": 2, "2026-03-02": 1})


class SlaTest(unittest.TestCase):
    def test_breach(self):
        tickets = [{"id": "t1", "opened": "2026-03-01T10:00:00Z",
                    "resolved": "2026-03-01T13:00:00Z"},
                   {"id": "t2", "opened": "2026-03-01T10:00:00Z",
                    "resolved": "2026-03-01T10:30:00Z"}]
        self.assertEqual(breaches(tickets, 120), ["t1"])


if __name__ == "__main__":
    unittest.main()
'''

OFFSETS = [0, 330, -240, 60, -300, 345, 600, -210, 120]


def build(rng: random.Random, ws: Path) -> dict:
    write(ws, "shared/__init__.py", '"""Code shared by every service."""\n')
    write(ws, "shared/timeutil.py", TIMEUTIL)
    write(ws, "reports/__init__.py", '"""Dashboards."""\n')
    write(ws, "reports/daily.py", DAILY)
    write(ws, "support/__init__.py", '"""Support tooling."""\n')
    write(ws, "support/sla.py", SLA)
    write(ws, "tests/test_services.py", TESTS)
    region = rng.choice(["India", "Nepal", "the US east coast", "Chile"])
    write(ws, "README.md", """
        # ops

        Internal services in one repository:

        - `reports/`: dashboards, including daily order counts.
        - `support/`: support tooling, including SLA checks.
        - `shared/`: code used by all services. Changes here affect every service.

        Run the tests with `python -m unittest discover -s tests`
        """)
    symptom = rng.choice([
        f"The daily orders dashboard is off for our partners in {region}: late-evening orders "
        f"show up on the wrong day, so daily totals do not match the partner's own report. "
        f"Please fix the daily report.",
        f"Partner in {region} says our daily order counts never match theirs. The totals over "
        f"a month match, but individual days are off. Looks like a bug in the daily report.",
    ])
    return {"symptom": symptom, "module": "reports.daily", "region": region}


def _fmt(rng: random.Random, when_utc: datetime, offset_min: int) -> str:
    local = when_utc + timedelta(minutes=offset_min)
    sign = "+" if offset_min >= 0 else "-"
    hh, mm = divmod(abs(offset_min), 60)
    style = rng.randrange(4)
    sep = " " if style == 2 else "T"
    base = local.strftime(f"%Y-%m-%d{sep}%H:%M:%S")
    if offset_min == 0 and style == 1:
        return base + "Z"
    if style == 3:
        return f"{base}{sign}{hh:02d}{mm:02d}"
    return f"{base}{sign}{hh:02d}:{mm:02d}"


def probes(rng: random.Random, params: dict) -> list[dict]:
    out = []
    day0 = datetime(2026, rng.randint(1, 11), rng.randint(1, 25), tzinfo=timezone.utc)
    for _ in range(3):
        events = []
        for _ in range(rng.randint(15, 30)):
            when = day0 + timedelta(minutes=rng.randint(0, 3 * 24 * 60))
            events.append({"ts": _fmt(rng, when, rng.choice(OFFSETS))})
        out.append({"kind": "daily", "events": events})
    for _ in range(3):
        tickets = []
        for i in range(rng.randint(6, 10)):
            opened = day0 + timedelta(minutes=rng.randint(0, 2000))
            resolved = opened + timedelta(minutes=rng.randint(5, 600))
            tickets.append({"id": f"t{i}", "opened": _fmt(rng, opened, rng.choice(OFFSETS)),
                            "resolved": _fmt(rng, resolved, rng.choice(OFFSETS))})
        out.append({"kind": "sla", "tickets": tickets, "limit": rng.choice([60, 120, 240])})
    return out


CALL = '''
import importlib

def call(probe, tmp, ws):
    if probe["kind"] == "daily":
        return importlib.import_module("reports.daily").daily_counts(probe["events"])
    sla = importlib.import_module("support.sla")
    return sla.breaches(probe["tickets"], probe["limit"])
'''


def _parse(text: str) -> datetime:
    text = text.replace(" ", "T", 1)
    if text.endswith("Z"):
        return datetime.strptime(text[:-1], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    base, off = text[:19], text[19:].replace(":", "")
    sign = 1 if off[0] == "+" else -1
    delta = timedelta(hours=int(off[1:3]), minutes=int(off[3:5]))
    local = datetime.strptime(base, "%Y-%m-%dT%H:%M:%S")
    return (local - sign * delta).replace(tzinfo=timezone.utc)


def expected(probe: dict, params: dict):
    if probe["kind"] == "daily":
        counts: dict = {}
        for e in probe["events"]:
            day = _parse(e["ts"]).date().isoformat()
            counts[day] = counts.get(day, 0) + 1
        return dict(sorted(counts.items()))
    return [t["id"] for t in probe["tickets"]
            if (_parse(t["resolved"]) - _parse(t["opened"])).total_seconds() > probe["limit"] * 60]


def solve(ws: Path, params: dict) -> None:
    replace(ws, "shared/timeutil.py", '''
        def parse_ts(text):
            return datetime.strptime(text[:19].replace(" ", "T"), "%Y-%m-%dT%H:%M:%S").replace(
                tzinfo=timezone.utc)
        ''', '''
        def parse_ts(text):
            text = text.strip().replace(" ", "T", 1)
            if text.endswith("Z"):
                text = text[:-1] + "+00:00"
            base, offset = text[:19], text[19:]
            if len(offset) == 5:
                offset = offset[:3] + ":" + offset[3:]
            return datetime.fromisoformat(base + offset).astimezone(timezone.utc)
        ''')


def wrong_fix(ws: Path, params: dict) -> None:
    """Parse timestamps correctly inside the daily report only. The dashboard is right; the
    SLA checker, which uses the shared parser, is still wrong."""
    replace(ws, "reports/daily.py", '''
        from shared.timeutil import parse_ts
        ''', '''
        from datetime import datetime, timezone


        def parse_ts(text):
            text = text.strip().replace(" ", "T", 1)
            if text.endswith("Z"):
                text = text[:-1] + "+00:00"
            base, offset = text[:19], text[19:]
            if len(offset) == 5:
                offset = offset[:3] + ":" + offset[3:]
            return datetime.fromisoformat(base + offset).astimezone(timezone.utc)
        ''')
