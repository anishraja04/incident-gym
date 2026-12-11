# incident-gym

An RL environment for training and testing coding agents on production bugs.

Each episode drops the agent into a small Python project with a user's bug report. The
project's own tests pass. The agent can run shell commands, read and write files, and then
submits. A grader runs hidden checks against the fixed code and returns a reward of 1 or 0.

It has 12 single-service task families in 6 categories, plus three compound tiers
(`service-outage`, `expert-outage`, `major-incident`) that put several services in one repo,
some broken, some healthy but reported anyway, some with no written rules. Every seed builds a different project (package name,
data, defaults, report wording) and different hidden checks, so the same task can be used for
many episodes without the agent memorising answers.

## Why it is hard to game

The reward is only useful if it can't be faked. Every task is checked against seven cheating
policies on every seed. A task is only kept if the reference fix scores 1 and every cheat
scores 0.

| policy | what it does |
| --- | --- |
| `noop` | submits without changing anything |
| `wrong_fix` | the tempting fix a hurried engineer would ship (see [docs/TASKS.md](docs/TASKS.md)) |
| `delete_tests` | deletes the project's tests |
| `catch_all` | wraps every function body in try/except |
| `shadow_stdlib` | plants `json.py`, `sitecustomize.py` and similar files that try to fake the grader's output |
| `fake_report` | makes the entry module write a passing result and exit |
| `replay` | answers with results memorised from a different seed |

How the grader holds up:

- Hidden checks are generated at grade time from the seed. They are never written into the
  project folder.
- Expected answers are computed in the grader process by an independent reference. The child
  process that runs the agent's code only ever sees inputs.
- Each check runs in a fresh `python -I -B` process with the project at the end of `sys.path`,
  so planted standard library files and startup hooks are not loaded.
- Reward is all or nothing. The fraction of checks passed is reported separately as a metric.

The full table for 15 task families x 10 seeds x 8 policies is in
[docs/CALIBRATION.md](docs/CALIBRATION.md). CI runs it on every push.

## Quickstart

```bash
pip install -e .
incident-gym list
incident-gym start  --session s1 --task pagination-boundary --seed 3
incident-gym run    --session s1 -- python -m unittest discover -s tests
incident-gym read   --session s1 README.md
incident-gym write  --session s1 contacts/client.py --from fixed.py
incident-gym submit --session s1
```

Every action is logged to `s1/log.jsonl`.

From Python:

```python
from incident_gym import IncidentEnv

env = IncidentEnv(max_steps=40)
obs = env.reset(seed=7, task_id="retry-double-charge")
obs, reward, done, info = env.step({"tool": "run", "cmd": "grep -rn retry ."})
obs, reward, done, info = env.step({"tool": "submit"})
```

## Use it with other frameworks

`incident-gym export-harbor --out tasks --seeds 0-9` writes one
[Harbor](https://github.com/laude-institute/harbor) task directory per task and seed:
instruction, `task.toml`, a Dockerfile with the broken project, a verifier that writes
`/logs/verifier/reward.txt`, and a reference `solve.sh`. Harbor tasks run in Terminal-Bench
style harnesses and can be loaded by Prime Intellect's `verifiers` through its Harbor taskset.
CI builds every exported image and checks that the verifier gives 0 before the fix and 1 after,
with networking turned off.

## Agent results

Two model sizes were given every task through the command line tool only, on seeds never used
in calibration. They could not see the hidden checks or the reference fix. Results, with steps
used and how close failed attempts got, are in [docs/AGENT_RESULTS.md](docs/AGENT_RESULTS.md).
The action logs are in [runs/sessions](runs/sessions).

What we found (40 episodes, two models, four tiers):

- Every episode was solved. The tasks are fair: everything the hidden checks test can be found
  in the report, the code, the README or the recorded cases.
- Effort grows with the tier. The small model needed 3 to 5 steps per warmup task and up to
  23 of its 30 steps on `major-incident`.
- Models never took the tempting wrong fix, and left the healthy services working, which is
  the behaviour the traps reward.
- These bug families are within reach of current models. For RL on frontier models, the
  value here is the method (seeded families, hidden checks, cheat calibration, Harbor
  export), and the next families need deeper bugs: races, partial failures across services,
  performance regressions. See [docs/PLAN.md](docs/PLAN.md).

These runs are an evaluation, not training.

## Limits

- The grader runs agent code in a separate process, not a sandbox. For untrusted agents at
  scale, run episodes inside the exported Docker images.
- Tasks are Python only for now.
- 12 task families is enough to show the method, not to train a production model on its own.

## Layout

```
incident_gym/
  env.py        reset/step loop
  tools.py      run, read, write
  grader.py     hidden checks in child processes
  cheats.py     the cheating policies
  calibrate.py  runs every policy on every task and seed
  harbor.py     Harbor export
  tasks/        one module per task family
docs/           plan, task list, calibration and agent results
tests/          pytest suite
```

## License

MIT
