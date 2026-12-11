"""Major incident: six broken services, two healthy ones reported anyway, no written rules,
and a tight step budget.

Same building blocks as expert-outage. What changes is scale and budget. Fixing six services
in 30 steps leaves little room for wandering: the agent has to triage the handover, skip the
reports that are not real, and verify efficiently. This is the tier meant to separate agents
that plan from agents that only react.
"""

from __future__ import annotations

import random
from pathlib import Path

from incident_gym.tasks import service_outage as _base

ID = "major-incident"
TITLE = "Large incident after a bad release; specs lost; tight budget"
CATEGORY = "compound"
DIFFICULTY = "expert"
ENTRY = ("", "")
CALL = _base.CALL
MAX_STEPS = 30

probes = _base.probes
expected = _base.expected
solve = _base.solve
wrong_fix = _base.wrong_fix


def build(rng: random.Random, ws: Path) -> dict:
    return _base.build_parts(rng, ws, evidence=True, broken_count=6, healthy_count=2)
