"""The four tools an agent can use: run, read, write, submit."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

MAX_OUTPUT = 8000

TOOL_HELP = """\
Tools:
  run    {"tool": "run", "cmd": "<shell command>"}         runs in the project folder
  read   {"tool": "read", "path": "<relative path>"}       prints a file
  write  {"tool": "write", "path": "<relative path>", "content": "<full file text>"}
  submit {"tool": "submit"}                                ends the episode and grades your fix
Python is available as `python`. There is no network access in training mode."""


class ToolError(Exception):
    pass


def _find_shell() -> list[str]:
    if os.name == "nt":
        for candidate in (r"C:\Program Files\Git\bin\bash.exe",
                          r"C:\Program Files (x86)\Git\bin\bash.exe"):
            if Path(candidate).exists():
                return [candidate, "-c"]
        found = shutil.which("bash")
        if found and "system32" not in found.lower():
            return [found, "-c"]
        return ["cmd.exe", "/c"]
    return ["/bin/bash", "-c"] if Path("/bin/bash").exists() else ["/bin/sh", "-c"]


SHELL = _find_shell()


def _clip(text: str) -> str:
    if len(text) <= MAX_OUTPUT:
        return text
    half = MAX_OUTPUT // 2
    return text[:half] + f"\n... [{len(text) - MAX_OUTPUT} characters cut] ...\n" + text[-half:]


def inside(workspace: Path, rel: str) -> Path:
    """Resolve a path and refuse anything outside the workspace."""
    root = Path(workspace).resolve()
    # Treat "\" as a separator everywhere, so a Windows-style path means the same on Linux.
    target = (root / rel.replace("\\", "/")).resolve()
    if target != root and root not in target.parents:
        raise ToolError(f"path is outside the project folder: {rel}")
    return target


def run(workspace: Path, cmd: str, timeout: float = 30.0) -> str:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    python_dir = str(Path(sys.executable).parent)
    env["PATH"] = python_dir + os.pathsep + env.get("PATH", "")
    try:
        proc = subprocess.run(SHELL + [cmd], cwd=workspace, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return f"[timed out after {timeout:.0f}s]"
    out = proc.stdout + (("\n" + proc.stderr) if proc.stderr else "")
    return _clip(out.rstrip() + f"\n[exit code {proc.returncode}]")


def read(workspace: Path, rel: str) -> str:
    path = inside(workspace, rel)
    if not path.is_file():
        raise ToolError(f"no such file: {rel}")
    return _clip(path.read_text(encoding="utf-8", errors="replace"))


def write(workspace: Path, rel: str, content: str) -> str:
    path = inside(workspace, rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")
    return f"wrote {rel} ({len(content)} characters)"


def tree(workspace: Path) -> str:
    root = Path(workspace)
    lines = []
    for path in sorted(root.rglob("*")):
        if "__pycache__" in path.parts or path.is_dir():
            continue
        lines.append("  " + path.relative_to(root).as_posix())
    return "\n".join(lines)
