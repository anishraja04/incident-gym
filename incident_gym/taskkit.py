"""Small helpers shared by task modules."""

from __future__ import annotations

import textwrap
from pathlib import Path


def write(ws: Path, rel: str, text: str) -> Path:
    """Write a file into the workspace, removing the common indent of a triple-quoted block."""
    path = Path(ws) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    body = textwrap.dedent(text)
    if body.startswith("\n"):
        body = body[1:]
    path.write_text(body, encoding="utf-8", newline="\n")
    return path


CHANGES = [
    "Bump dependencies", "Add request timing to logs", "Fix typo in error message",
    "Move settings into one module", "Add a health check endpoint", "Speed up CI",
    "Drop support for Python 3.9", "Add retry metrics", "Tidy up README",
    "Rename internal helper", "Add type hints to public functions", "Pin the base image",
]


def add_history(rng, ws: Path) -> None:
    """Give each generated project its own short, plausible change history."""
    major, minor = rng.randint(0, 3), rng.randint(1, 19)
    lines = ["# Changelog", ""]
    for i in range(rng.randint(3, 6)):
        version = f"{major}.{minor - i}.{rng.randint(0, 9)}" if minor - i >= 0 else f"{major}.0.{i}"
        month, day = rng.randint(1, 11), rng.randint(1, 28)
        lines.append(f"## {version} - 2026-{month:02d}-{day:02d}")
        lines.extend(f"- {c}" for c in rng.sample(CHANGES, rng.randint(1, 3)))
        lines.append("")
    (Path(ws) / "CHANGELOG.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")


def replace(ws: Path, rel: str, old: str, new: str) -> None:
    """Replace one block in a workspace file.

    Both blocks are dedented, then matched as whole lines at indents of 0 to 20 spaces, so a
    block taken from inside a function can be written at any indent here. Fails loudly if the
    block is missing.
    """
    path = Path(ws) / rel
    text = path.read_text(encoding="utf-8")
    old_d = textwrap.dedent(old).strip("\n")
    new_d = textwrap.dedent(new).strip("\n")
    for pad in range(0, 24, 4):
        old_p = textwrap.indent(old_d, " " * pad) if pad else old_d
        if text.startswith(old_p):
            start = 0
        else:
            found = text.find("\n" + old_p)
            if found < 0:
                continue
            start = found + 1
        new_p = textwrap.indent(new_d, " " * pad) if pad else new_d
        text = text[:start] + new_p + text[start + len(old_p):]
        path.write_text(text, encoding="utf-8", newline="\n")
        return
    raise ValueError(f"block not found in {rel}:\n{old_d}")
