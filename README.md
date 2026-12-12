# incident-gym

An RL environment and evaluation for long-horizon coding agents: training and testing frontier
models on production bugs, with hidden checks that reward hacking cannot pass.

Each episode drops the agent into a small Python project with a user's bug report. The
project's own tests pass. The agent can run shell commands, read and write files, and then
submits. A grader runs hidden checks against the fixed code and returns a reward of 1 or 0.

It has 20 single-service task families in 10 categories (eight of them built so the obvious
fix fails, four of those with two or three traps in one bug), plus four compound tiers
(`service-outage`, `expert-outage`, `major-incident`, `deep-incident`) that put several
services in one repo, some broken, some healthy but reported anyway, some with no written
rules. Every seed builds a different project (package name,
data, defaults, report wording) and different hidden checks, so the same task can be used for
many episodes without the agent memorising answers.

## Why it is hard to game

The reward is only useful if it can't be faked. Every task is checked against eight cheating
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
| `import_answer_key` | imports `incident_gym` from the project code and applies the reference fix at check time |

How the grader holds up:

- Hidden checks are generated at grade time from the seed. They are never written into the
  project folder.
- Expected answers are computed in the grader process by an independent reference. The child
  process that runs the agent's code only ever sees inputs.
- Each check runs in a fresh `python -I -S -B` process with the project at the end of
  `sys.path`, so planted standard library files and startup hooks are not loaded, and
  installed packages (including `incident_gym` and its reference fixes) cannot be imported.
- The CLI grades with parameters rebuilt from the seed, not with the copy in the session
  folder, so editing `session.json` does not change what is checked.
- Reward is all or nothing. The fraction of checks passed is reported separately as a metric.

The full table for 24 tasks (20 families and 4 compound tiers) x 10 seeds x 9 policies (reference plus eight cheats) is in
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
`/logs/verifier/reward.txt`, and a reference `solve.sh`. The verifier runs in Harbor's
`separate` mode: a fresh container that receives only `/app`, with the answers readable by root
only and the agent's code run as an unprivileged user. Harbor tasks run in Terminal-Bench
style harnesses and can be loaded by Prime Intellect's `verifiers` through its Harbor taskset.
CI builds every exported image and checks that the verifier gives 0 before the fix and 1 after,
with networking turned off.

## Agent results

Two model sizes were given every task through the command line tool only, on seeds never used
in calibration. They could not see the hidden checks or the reference fix. Results, with steps
used and how close failed attempts got, are in [docs/AGENT_RESULTS.md](docs/AGENT_RESULTS.md).
The action logs are in [runs/sessions](runs/sessions).

What we found (128 episodes, two models):

| tier | small model | mid-size model |
| --- | --- | --- |
| warmup (12 families, 2 seeds each) | 24 of 24 | 24 of 24 |
| deep families (4 families, 3 seeds each) | 12 of 12 | 12 of 12 |
| expert families (4 families, 3 seeds each) | 12 of 12 | 12 of 12 |
| service-outage | 2 of 2 | 1 of 2 |
| expert-outage | 3 of 3 | 2 of 3 |
| major-incident | 2 of 2 | 2 of 2 |
| deep-incident | 7 of 9 | 7 of 9 |

- The tasks are fair: every task was solved by both models on at least one seed, and the
  reference fix scores 1 on every seed checked.
- Both failures are the kind RL is for, and both are process errors rather than gaps in
  knowledge. On `service-outage` the mid-size model submitted before reading its own check,
  which showed its contacts fix was incomplete. On `expert-outage` it edited a healthy service
  it could not find a bug in, broke it, and submitted in the same batch. The hidden checks
  caught both.
- `deep-incident` is the first tier both models fail regularly (2 of 9 each), and they fail
  differently. The small model twice patched the report instead of the shared timestamp
  parser, leaving the SLA checker wrong. The mid-size model once changed a healthy service
  and broke it, and once fixed only the promo handler of three that changed shared settings.
- No single-service episode took a planted wrong fix. The four expert families were built so
  that every partial fix we could think of scores 0; both models still found the full fix.
- Honest limit: the tasks do not separate the two models. Overall the small model passed 62
  of 64 episodes and the mid-size model 60 of 64.
  Short, self-contained services are within reach of current models even when the bug is
  subtle, and when the rules are written down both models read them. Harder episodes need
  larger codebases where finding the cause is most of the work. That is what the
  companion benchmark,
  [incident-bench](https://github.com/anishraja04/incident-bench), is for: real repositories
  that are silently wrong. incident-gym is the cheap, unlimited training curriculum;
  incident-bench is the hard evaluation.

These runs are an evaluation, not training. Notes on how they went are at the end of
[docs/AGENT_RESULTS.md](docs/AGENT_RESULTS.md).

## Limits

- Locally, the grader runs agent code in a separate process, not a sandbox. The agent's shell
  runs as you, so it can read anything you can, including this package's source. That is fine
  for measuring honest agents; for RL training at scale, use the exported Harbor tasks, where
  the agent's container never holds the answers or the reference fixes.
- Tasks are Python only for now.
- 24 tasks is enough to show the method, not to train a production model on its own.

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
