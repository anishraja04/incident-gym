"""Child process started by the grader for one probe.

Started as: python -I -S -B probe.py <call.py> <workspace> <probe_dir>

-I keeps PYTHONPATH, user site-packages and the script folder off the import path. -S skips
site-packages entirely, so the agent's code cannot import incident_gym (and its reference
fixes) or any other installed package. The workspace is appended to the end of sys.path, so a
file in it cannot replace a standard library module. This process only produces outputs. The
correct answers live in the parent.
"""

import json
import sys


def main() -> None:
    call_path, workspace, probe_dir = sys.argv[1:4]
    sys.path.append(workspace)
    namespace: dict = {"__name__": "incident_gym_probe"}
    with open(call_path, encoding="utf-8") as fh:
        exec(compile(fh.read(), call_path, "exec"), namespace)
    with open(f"{probe_dir}/probe.json", encoding="utf-8") as fh:
        probe = json.load(fh)
    result = namespace["call"](probe, probe_dir, workspace)
    with open(f"{probe_dir}/out.json", "w", encoding="utf-8") as fh:
        json.dump({"result": result}, fh)


if __name__ == "__main__":
    main()
