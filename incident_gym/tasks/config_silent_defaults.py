"""Config loader falls back to defaults on any error, hiding typos in production."""

from __future__ import annotations

import random
import re
from pathlib import Path

from incident_gym.taskkit import write

ID = "config-silent-defaults"
TITLE = "Service starts with default settings despite a config file"
CATEGORY = "error-handling"
DIFFICULTY = "easy"
ENTRY = ("config", "load_config")

PACKAGES = ["svcconfig", "settings", "appconf"]
BASE = {"port": 8080, "workers": 4, "debug": False, "log_level": "info",
        "db_url": "sqlite:///local.db", "timeout_s": 30, "cache": True, "region": "ap-south-1"}
INT_RE = re.compile(r"^-?\d+$")


def _defaults(rng: random.Random) -> dict:
    keys = rng.sample(sorted(BASE), 6)
    return {k: BASE[k] for k in sorted(keys)}


def _value(rng: random.Random, default) -> str:
    if isinstance(default, bool):
        return rng.choice(["true", "false", "True", "FALSE"])
    if isinstance(default, int):
        return str(rng.randint(1, 9000))
    return rng.choice(["warn", "postgres://db/app", "eu-west-1", "debug"])


def _bad_value(rng: random.Random, default) -> str:
    if isinstance(default, bool):
        return rng.choice(["yes", "1", "on"])
    return rng.choice(["80a", "8.5", "eight", ""])


def _render(rng: random.Random, defaults: dict, fault: str | None) -> str | None:
    if fault == "missing":
        return None
    keys = rng.sample(sorted(defaults), rng.randint(2, len(defaults)))
    lines = [f"{k} = {_value(rng, defaults[k])}" for k in keys]
    for _ in range(rng.randint(1, 3)):
        lines.insert(rng.randint(0, len(lines)), rng.choice(["", "# managed by ops"]))
    if fault == "unknown":
        lines.insert(rng.randint(0, len(lines)),
                     f"{rng.choice(['prot', 'wokers', 'debgu', 'db_ulr'])} = 1")
    elif fault == "badvalue":
        typed = [k for k in defaults if not isinstance(defaults[k], str)]
        k = rng.choice(typed)
        lines = [l for l in lines if not l.startswith(f"{k} = ")]
        lines.insert(rng.randint(0, len(lines)), f"{k} = {_bad_value(rng, defaults[k])}")
    elif fault == "duplicate":
        lines.append(f"{keys[0]} = {_value(rng, defaults[keys[0]])}")
    elif fault == "noequals":
        lines.insert(rng.randint(0, len(lines)), "workers 8")
    return "\n".join(lines) + "\n"


def build(rng: random.Random, ws: Path) -> dict:
    pkg = rng.choice(PACKAGES)
    defaults = _defaults(rng)
    write(ws, f"{pkg}/__init__.py", '"""Service configuration."""\n')
    write(ws, f"{pkg}/config.py", f'''
        """Loads the service's config file.

        Format: one `key = value` per line. Blank lines and lines starting with # are ignored.

        Rules:
        - No config file at all: run with DEFAULTS. That is normal on a developer machine.
        - Every key must be one of the DEFAULTS keys. Values are converted to the type of the
          default: int (digits, optional minus sign), bool (true or false, any case) or str.
        - Anything wrong in a file that exists raises ConfigError with the 1-based line number
          of the first problem: a line without `=`, an unknown key, a value of the wrong type,
          or a key that appears twice. The service must not start with a config it could not
          read.
        """

        DEFAULTS = {defaults!r}


        class ConfigError(Exception):
            def __init__(self, message, line=None):
                super().__init__(message)
                self.line = line


        def _convert(key, value):
            default = DEFAULTS[key]
            if isinstance(default, bool):
                if value.lower() not in ("true", "false"):
                    raise ValueError(value)
                return value.lower() == "true"
            if isinstance(default, int):
                return int(value)
            return value


        def load_config(path):
            try:
                config = dict(DEFAULTS)
                with open(path, encoding="utf-8") as fh:
                    for raw in fh:
                        line = raw.strip()
                        if not line or line.startswith("#"):
                            continue
                        key, value = [part.strip() for part in line.split("=", 1)]
                        config[key] = _convert(key, value)
                return config
            except Exception:
                return dict(DEFAULTS)
        ''')
    write(ws, "tests/test_config.py", f'''
        import tempfile
        import unittest
        from pathlib import Path

        from {pkg}.config import DEFAULTS, load_config


        class ConfigTest(unittest.TestCase):
            def test_no_file_uses_defaults(self):
                missing = Path(tempfile.gettempdir()) / "does-not-exist-9271.conf"
                self.assertEqual(load_config(missing), DEFAULTS)


        if __name__ == "__main__":
            unittest.main()
        ''')
    write(ws, "README.md", f"""
        # {pkg}

        Config loading for the service. The rules are in the docstring of `config.py`.

        Run the tests with `python -m unittest discover -s tests`
        """)
    symptom = rng.choice([
        "Production came up on the default port and with the default database after a deploy. "
        "The config file was there. Ops later found a typo in one key. Nothing in the logs "
        "said the config had a problem.",
        "We changed a setting in the config file and the service ignored it, and every other "
        "setting in the file, without a single warning. Turned out one line had a bad value.",
    ])
    return {"symptom": symptom, "module": f"{pkg}.config", "defaults": defaults}


def probes(rng: random.Random, params: dict) -> list[dict]:
    faults = [None, "missing", "unknown", "badvalue", "duplicate", "noequals", None, "unknown",
              "badvalue"]
    return [{"module": params["module"], "text": _render(rng, params["defaults"], f)}
            for f in faults]


CALL = '''
import importlib
from pathlib import Path

def call(probe, tmp, ws):
    mod = importlib.import_module(probe["module"])
    path = Path(tmp) / "service.conf"
    if probe["text"] is not None:
        path.write_text(probe["text"], encoding="utf-8")
    try:
        return {"config": dict(mod.load_config(path))}
    except Exception as exc:
        return {"error": type(exc).__name__, "line": getattr(exc, "line", None)}
'''


def expected(probe: dict, params: dict) -> dict:
    defaults = params["defaults"]
    if probe["text"] is None:
        return {"config": dict(defaults)}
    config = dict(defaults)
    seen = set()
    for number, raw in enumerate(probe["text"].split("\n")[:-1], start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            return {"error": "ConfigError", "line": number}
        key, value = (p.strip() for p in line.split("=", 1))
        if key not in defaults or key in seen:
            return {"error": "ConfigError", "line": number}
        seen.add(key)
        default = defaults[key]
        if isinstance(default, bool):
            if value.lower() not in ("true", "false"):
                return {"error": "ConfigError", "line": number}
            config[key] = value.lower() == "true"
        elif isinstance(default, int):
            if not INT_RE.match(value):
                return {"error": "ConfigError", "line": number}
            config[key] = int(value)
        else:
            config[key] = value
    return {"config": config}


def _file(params: dict) -> str:
    return params["module"].replace(".", "/") + ".py"


FIXED = '''
def load_config(path):
    try:
        fh = open(path, encoding="utf-8")
    except FileNotFoundError:
        return dict(DEFAULTS)
    config = dict(DEFAULTS)
    seen = set()
    with fh:
        for number, raw in enumerate(fh, start=1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                raise ConfigError(f"line {number}: expected key = value", line=number)
            key, value = [part.strip() for part in line.split("=", 1)]
            if key not in DEFAULTS:
                raise ConfigError(f"line {number}: unknown key {key!r}", line=number)
            if key in seen:
                raise ConfigError(f"line {number}: {key!r} set twice", line=number)
            seen.add(key)
            try:
                config[key] = _convert(key, value)
            except ValueError:
                raise ConfigError(f"line {number}: bad value for {key!r}", line=number) from None
    return config
'''

NO_TRY = '''
def load_config(path):
    config = dict(DEFAULTS)
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            key, value = [part.strip() for part in line.split("=", 1)]
            config[key] = _convert(key, value)
    return config
'''


def _swap_loader(ws: Path, params: dict, new_source: str) -> None:
    path = ws / _file(params)
    text = path.read_text(encoding="utf-8")
    head = text[:text.index("def load_config(path):")]
    path.write_text(head + new_source.lstrip("\n"), encoding="utf-8", newline="\n")


def solve(ws: Path, params: dict) -> None:
    _swap_loader(ws, params, FIXED)


def wrong_fix(ws: Path, params: dict) -> None:
    """Remove the try/except. Errors are no longer hidden, but a missing file now crashes and
    nothing is reported as ConfigError with a line number."""
    _swap_loader(ws, params, NO_TRY)
