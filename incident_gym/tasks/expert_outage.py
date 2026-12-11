"""Expert tier: like service-outage, but no service has its written rules.

Each service's README keeps its description and loses its rules. In their place are cases
recorded from the old system and a script that replays them. The agent has to infer each rule
from the cases, the code and the reports, then fix three services and leave the healthy one
alone. Hidden checks use fresh cases from the same generator, so a fix that only matches the
recorded inputs scores 0.
"""

from __future__ import annotations

import random
from pathlib import Path

from incident_gym.tasks import service_outage as _base

ID = "expert-outage"
TITLE = "Several reports after a release; the service specs were lost"
CATEGORY = "compound"
DIFFICULTY = "expert"
ENTRY = ("", "")
CALL = _base.CALL

probes = _base.probes
expected = _base.expected
solve = _base.solve
wrong_fix = _base.wrong_fix


def build(rng: random.Random, ws: Path) -> dict:
    return _base.build_parts(rng, ws, evidence=True)
