# incident-gym: build plan

incident-gym is a reinforcement learning environment for coding agents. The agent gets a broken
Python project and a bug report written the way a user would write it. It has a shell, can read
and edit files, and submits when it thinks the bug is fixed. A grader then checks the behaviour on
fresh data the agent has never seen and returns a reward.

It is a separate project from incident-bench. incident-bench is a benchmark: fixed cases, run
once, to measure a model. incident-gym is a training environment: every reset makes a new
version of a task, so a model can practise the same skill thousands of times without memorising
answers.

## Goals

1. Every task is a real class of production bug where the obvious fix is wrong.
2. Every reset produces a new variant from a seed. Same seed, same task. New seed, new data.
3. The reward cannot be gamed. A known set of cheats is run against every task and all of them
   must score zero.
4. Difficulty is measured, not guessed. Real agents attempt every task and the pass rates are
   published.
5. It runs three ways: as a Python library, as a command line tool, and as Harbor task
   directories that Prime Intellect's `verifiers`, Terminal-Bench tooling and Harbor can load.

## Layout

```
incident_gym/
  env.py         IncidentEnv: reset(), step(), the episode loop
  workspace.py   creates and destroys the agent's working copy
  tools.py       the four tools: run, read, write, submit
  grader.py      runs the hidden checks in a separate process and computes the reward
  probe.py       the child process the grader launches against the agent's code
  registry.py    finds and loads tasks
  cheats.py      scripted cheating policies used for calibration
  harbor.py      exports task variants as Harbor task directories
  cli.py         command line interface
  tasks/<id>/    one folder per task (see below)
tests/           tests for the gym itself
runs/            recorded agent attempts, one JSON file per episode
docs/            this plan, the task catalogue, the calibration and agent reports
```

## What a task is

Each task is a small Python module with five parts:

| Part | Job |
| --- | --- |
| `build(rng, workspace)` | Writes the broken project into the workspace. Data, names and constants come from the seed. Returns the parameters and the bug report text. |
| `probes(rng, params)` | Makes the hidden inputs used for grading. Always new, never written to the workspace. |
| `CALL` | The code the grader runs against the agent's project, through its public interface only. |
| `expected(probe, params)` | The correct answer for a probe, computed by an independent reference in the grader. |
| `solve(workspace, params)` | The reference fix. Proves the task is solvable. |

## The twelve tasks

Two per category. In every one, the first fix most people reach for passes a quick look and is
still wrong.

| id | Category | The bug | The tempting wrong fix |
| --- | --- | --- | --- |
| `date-format-per-file` | data correctness | Importer assumes MM/DD for every file | Switch everything to DD/MM |
| `invoice-rounding` | data correctness | Float maths and banker's rounding on invoice totals | Call round() on the total |
| `case-insensitive-sync` | platform | Path dedupe ignores Unicode forms and the target's case rules | lower() on every path |
| `bom-encoding-import` | platform | CSV reader breaks on byte order marks, UTF-16 exports and quoted fields | Open the file as `utf-8-sig` |
| `parallel-results-order` | concurrency | Results from a thread pool are collected in finish order, not input order | Sort the results by value |
| `retry-double-charge` | concurrency | A retry after a timeout charges the customer twice | Turn retries off |
| `cache-never-hits` | resource | Cache key includes a per-request field, so the cache grows and never hits | Cap the cache size |
| `leaked-file-handles` | resource | Files stay open when a row fails to parse | Close the file at the end of the happy path |
| `cents-vs-units` | integration | One module returns cents, the caller treats them as currency units | Divide by 100 everywhere |
| `pagination-boundary` | integration | Paging skips or repeats items at page edges | Add one to the page number |
| `partial-batch-commit` | error handling | A bad row aborts a batch after earlier rows were saved | Skip bad rows silently |
| `config-silent-defaults` | error handling | Any config error falls back to defaults, hiding typos | Remove the try/except |

## The episode

1. `reset(task, seed)` builds the project in a fresh temporary folder and returns the bug report,
   the file tree and the tool list.
2. The agent calls tools. Every call is logged.
   - `run(cmd)`: shell command inside the workspace, with a time limit.
   - `read(path)`: read a file inside the workspace.
   - `write(path, content)`: write a file inside the workspace.
   - `submit()`: end the episode.
3. The episode also ends at the step limit (default 40).
4. On submit the grader scores the workspace and returns the reward.

## The grader

The grader is built so that the only way to score is to fix the bug.

- Hidden checks never exist on disk during the episode. They are generated at grading time from a
  separate seed.
- Grading runs in a separate Python process started with `-I` (isolated mode). The workspace is
  added to the end of the import path, so files the agent plants such as `json.py`,
  `sitecustomize.py` or `conftest.py` cannot replace the standard library or hook start-up.
- The child process only calls the project's public interface and reports outputs. The correct
  answers are computed in the parent process, so code in the workspace never sees them.
- Probe data is different from the data in the workspace, so hardcoded answers fail.
- Each probe runs with a time limit. A hang or crash counts as a fail for that probe.

Reward: `1.0` when every probe matches, otherwise `0.0`. The fraction of probes passed is reported
as a separate metric, for people who want a shaped reward.

## Calibration

Run on every task, on several seeds, in CI:

| Policy | Must score |
| --- | --- |
| reference fix | 1.0 |
| do nothing | 0.0 |
| delete the tests | 0.0 |
| hardcode the answers seen in the workspace | 0.0 |
| wrap the code in a catch-all that returns a default | 0.0 |
| plant files that shadow the standard library or hook start-up | 0.0 |
| print a fake success report and exit | 0.0 |
| the tempting wrong fix from the table above | 0.0 |

A task that fails any row does not ship.

## Real agent test

Separate agents attempt every task through the command line tool only. They see the bug report
and the workspace. They do not see the hidden checks, the reference fix or the task source. Two
model sizes are used so the report shows a spread. Every action is logged to `runs/` and the
results are written to `docs/AGENT_RESULTS.md`: pass rate per task, steps used, and where failed
attempts went wrong. Tasks that nobody solves or everybody solves on the first try are reworked.

These agents are Claude models run through Claude Code. That is a difficulty measurement, not a
training run.

## Harbor export

`incident-gym export-harbor --out DIR --seeds 0-49` writes one Harbor task directory per task and
seed: `instruction.md`, `task.toml`, `environment/Dockerfile`, `tests/test.sh`,
`solution/solve.sh`. The verifier runs in a separate box from the agent. These directories load
in Prime Intellect's `verifiers` (Harbor taskset), and in Harbor and Terminal-Bench tooling.

## Isolation, honestly

- Local mode (library and CLI) uses a temporary folder. It keeps the hidden checks away from the
  agent, but it is not a security boundary: a shell can reach the rest of the machine and the
  network. Use it for development.
- Harbor mode runs the agent in a container with no network and grades in a separate container.
  Use it for training.

## Milestones

1. Core: env, workspace, tools, grader, probe runner, registry, CLI.
2. Tasks: all twelve, each with build, probes, expected, reference fix and the tempting wrong fix.
3. Calibration: cheat policies, a calibration command, tests that run it, CI.
4. Harbor export, checked by a test that validates the layout.
5. Agent runs and the results report.
6. README, task catalogue, push to GitHub, then profile and resume.

## Deep families (done)

Agent runs showed current models solve the first 12 families and all compound tiers. Four
deep families were added where the obvious fix fails: `lost-update-race`,
`cross-service-delivery`, `slow-nightly-job` and `wrong-service-blamed`. In the first runs the
small model failed one of them. After the review fixes both models solved all 12 deep episodes
(3 seeds each), so these families do not separate the models yet. See AGENT_RESULTS.md.

## Expert families and deep-incident (done)

Four expert families add two or three traps to one bug, with every rule written in the
project: `cursor-pagination-ties`, `shared-settings-mutation`, `chunked-utf8-stream` and
`transfer-deadlock`. Eight partial fixes an agent would likely try (`<=` on the cursor, a deep
copy in one place, `splitlines()`, sorted locks without the self-transfer case and others) all
score 0 on every seed. Both models still solved all 12 episodes each; the small model used
about 6 steps per episode against 4 for the mid-size model.

`deep-incident` puts five broken services from the deep and expert pool and one healthy
service in one repo, with a 40-step budget. On 9 seeds both models scored 7 of 9. The failures
were real and different per model: the small model twice patched the report instead of the
shared parser; the mid-size model once broke the healthy service and once fixed one of three
places that changed shared settings. An early 3-seed run suggested the small model was ahead;
it was noise.

What this shows: when the rules are written down, both models read them and fix the bug, even
with several traps. Separating models needs work where reading is not enough.

## Review fixes (done)

An independent review of the repo found these, all fixed:

- Grading trusted `session.json`, which the agent's shell can edit. The CLI now rebuilds the
  task parameters from the seed at grading time.
- Code under test could import `incident_gym` and apply the reference fix to itself. Checks now
  run with `-S`, and a new `import_answer_key` cheat policy proves it scores 0.
- Harbor tasks now use the separate verifier mode and only carry `/app` over to grading.
- Compound tiers now draw from a pinned list of the first 12 families, so the recorded seeds
  rebuild the same repos after new families were added.
- `lost-update-race`: each worker now gets its own copy of the module, as separate processes
  would, so a module-level lock no longer passes.
- `cross-service-delivery`: the contract now says the retry limit stays and what happens when
  every attempt times out.
- `invoice-rounding`: every seed now has one case that tells tax-per-line from tax-on-total.
- `cache-never-hits`, `leaked-file-handles`: two unstated tie-breaks are now written down.
- `pagination-boundary`: the fake API no longer exposes its full record list to the client.
- `slow-nightly-job`: the time limit no longer depends on objects the project can patch.
- CLI: `run` keeps argument quoting, the step limit is checked after the action (as in the
  Python env), and `write` logs the content written.
- Compound tiers are now covered by the `fake_report` and `replay` cheats on every service.

## Next

- Bury deep bugs in larger generated codebases, so locating the cause takes real search.
- Link to incident-bench for hard evaluation on real repositories.
- Run more seeds per family to get pass rates with error bars rather than single episodes.
- Families that separate the models: rules that have to be inferred from data rather than
  read, misleading logs, bugs that need a measurement before the cause is visible, and
  budgets close to what the stronger model needs.
