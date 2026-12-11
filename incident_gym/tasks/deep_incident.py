"""Deep incident: five services with hard bugs, one healthy service reported anyway.

Built like service-outage, but every service comes from the deep and expert families, where
the obvious fix scores 0. Each service keeps its written rules. What makes it hard is the
combination: five bugs that each need careful reading and a test of the fix, a healthy service
that must be left alone, and one 40-step budget for all of it.
"""

from __future__ import annotations

import random
from pathlib import Path

from incident_gym.tasks import service_outage as _base

ID = "deep-incident"
TITLE = "Five hard bugs after a release, one false alarm"
CATEGORY = "compound"
DIFFICULTY = "expert"
ENTRY = ("", "")
MAX_STEPS = 40
# Pinned like service_outage.POOL, so a seed always builds the same repo.
POOL = (
    "chunked-utf8-stream", "cross-service-delivery", "cursor-pagination-ties",
    "lost-update-race", "shared-settings-mutation", "slow-nightly-job", "transfer-deadlock",
    "wrong-service-blamed",
)
CALL = _base._call_source(POOL)

probes = _base.probes
expected = _base.expected
solve = _base.solve
wrong_fix = _base.wrong_fix


def build(rng: random.Random, ws: Path) -> dict:
    return _base.build_parts(rng, ws, evidence=False, broken_count=5, healthy_count=1,
                             pool=POOL)
