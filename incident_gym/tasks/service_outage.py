"""Hard tier: one platform repo, several services, one on-call handover note.

Each seed picks four of the single-service task families. Three are broken. The fourth has
been fixed already and appears in the handover as an unconfirmed report, so an agent that
"fixes" whatever it is told about can break working code. Reward is 1 only if every hidden
check passes for all four services.

The agent has to work out which reports are real, find the right service for each, read that
service's rules, fix three different kinds of bug, and leave the healthy service alone, all
inside one step budget.
"""

from __future__ import annotations

import importlib
import pkgutil
import random
import shutil
import tempfile
import textwrap
from pathlib import Path

from incident_gym.evidence import add_evidence
from incident_gym.taskkit import write

ID = "service-outage"
TITLE = "Several reports after a release, across different services"
CATEGORY = "compound"
DIFFICULTY = "hard"
ENTRY = ("", "")
BROKEN = 3
COMPOUND = {"service_outage", "expert_outage", "major_incident", "deep_incident"}
# The families a compound tier draws from. Pinned so a seed always builds the same repo, even
# when new families are added; recorded agent runs stay reproducible. New families go into a
# new tier rather than into this list.
POOL = (
    "bom-encoding-import", "cache-never-hits", "case-insensitive-sync", "cents-vs-units",
    "config-silent-defaults", "date-format-per-file", "invoice-rounding", "leaked-file-handles",
    "pagination-boundary", "parallel-results-order", "partial-batch-commit",
    "retry-double-charge",
)


def _families(pool=POOL):
    import incident_gym.tasks as pkg
    mods = []
    for info in pkgutil.iter_modules(pkg.__path__):
        if info.name.startswith("_") or info.name in COMPOUND:
            continue
        mods.append(importlib.import_module(f"incident_gym.tasks.{info.name}"))
    mods.sort(key=lambda m: m.ID)
    return {m.ID: m for m in mods if m.ID in pool}


def _any_family(family_id: str):
    """Look a family up by id, whichever tier's pool it came from."""
    return _families((family_id,))[family_id]


def _call_source(pool=POOL) -> str:
    sources = {tid: textwrap.dedent(m.CALL) for tid, m in _families(pool).items()}
    return (
        "import os, sys\n"
        f"_SOURCES = {sources!r}\n"
        "def call(probe, tmp, ws):\n"
        "    service = os.path.join(ws, 'services', probe['service'])\n"
        "    sys.path.append(service)\n"
        "    ns = {'__name__': 'incident_gym_part'}\n"
        "    exec(compile(_SOURCES[probe['family']], probe['family'], 'exec'), ns)\n"
        "    return ns['call'](probe['probe'], tmp, service)\n"
    )


CALL = _call_source()

INTRO = [
    "Handover from the overnight on-call. The release went out yesterday and support "
    "collected these reports. Some may be wrong. Please sort it out before the morning sync.",
    "Morning. Several tickets came in after yesterday's deploy. I did not get to the bottom "
    "of any of them. Not every report is necessarily a real bug.",
    "On-call notes, unresolved. Support forwarded the reports below. Check each one before "
    "changing anything; customers are not always right about the cause.",
]

UNCONFIRMED = [
    "Unconfirmed, could not reproduce: ",
    "One more, possibly a user mistake: ",
    "Reported once, nobody else has seen it: ",
]


def build(rng: random.Random, ws: Path) -> dict:
    return build_parts(rng, ws, evidence=False)


def build_parts(rng: random.Random, ws: Path, evidence: bool, broken_count: int = BROKEN,
                healthy_count: int = 1, pool=POOL) -> dict:
    families = _families(pool)
    chosen = rng.sample(sorted(families), broken_count + healthy_count)
    parts = []
    for index, family_id in enumerate(chosen):
        family = families[family_id]
        part_seed = rng.randrange(2**31)
        tmp = Path(tempfile.mkdtemp(prefix="igym-part-"))
        try:
            params = family.build(random.Random(f"{family_id}:build:{part_seed}"), tmp)
            healthy = index >= broken_count
            if healthy:
                family.solve(tmp, params)
            service = base = params["module"].split(".")[0]
            n = 2
            while (ws / "services" / service).exists():
                service, n = f"{base}-{n}", n + 1
            if evidence:
                add_evidence(family, tmp, params, part_seed)
            dest = ws / "services" / service
            shutil.copytree(tmp, dest, ignore=shutil.ignore_patterns("__pycache__"))
            dest.chmod(0o755)  # mkdtemp made it 0700; other users must be able to read it
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        parts.append({"family": family_id, "service": service, "seed": part_seed,
                      "healthy": healthy, "params": params})

    services = sorted(p["service"] for p in parts)
    write(ws, "README.md", "\n".join([
        "# platform", "",
        "One repository for the services below. Each service has its own README and tests.",
        "",
        *[f"- `services/{s}/`" for s in services], "",
        "To run one service's tests:", "",
        "    cd services/<name> && python -m unittest discover -s tests", "",
        "Public function names and signatures are used by other teams. Do not change them.",
        "",
    ]))
    broken = [p for p in parts if not p["healthy"]]
    rng.shuffle(broken)
    healthy = [p for p in parts if p["healthy"]]
    lines = [rng.choice(INTRO), ""]
    lines += [f"{i}. {p['params']['symptom'].strip()}" for i, p in enumerate(broken, 1)]
    for part, prefix in zip(healthy, rng.sample(UNCONFIRMED, len(healthy))):
        lines += ["", prefix + part["params"]["symptom"].strip()]
    first = broken[0]
    return {
        "symptom": "\n".join(lines),
        "module": f"services.{first['service']}.{first['params']['module']}",
        "parts": parts,
    }


def probes(rng: random.Random, params: dict) -> list:
    out = []
    for part in params["parts"]:
        family = _any_family(part["family"])
        part_rng = random.Random(f"{part['family']}:grade:{part['seed']}:{rng.randrange(2**31)}")
        for probe in family.probes(part_rng, part["params"]):
            out.append({"family": part["family"], "service": part["service"], "probe": probe})
    return out


def _part(params: dict, family_id: str) -> dict:
    return next(p for p in params["parts"] if p["family"] == family_id)


def expected(probe: dict, params: dict):
    family = _any_family(probe["family"])
    return family.expected(probe["probe"], _part(params, probe["family"])["params"])


def _service_dir(ws: Path, part: dict) -> Path:
    return Path(ws) / "services" / part["service"]


def solve(ws: Path, params: dict) -> None:
    for part in params["parts"]:
        if not part["healthy"]:
            _any_family(part["family"]).solve(_service_dir(ws, part), part["params"])


def wrong_fix(ws: Path, params: dict) -> None:
    """Fix two of the broken services properly and ship the tempting fix for the third."""
    broken = [p for p in params["parts"] if not p["healthy"]]
    for part in broken[:-1]:
        _any_family(part["family"]).solve(_service_dir(ws, part), part["params"])
    last = broken[-1]
    _any_family(last["family"]).wrong_fix(_service_dir(ws, last), last["params"])
