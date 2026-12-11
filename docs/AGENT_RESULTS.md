# Agent results

Agents worked only through the command line tool, on seeds never used in calibration. They saw the problem report and the project. They did not see the hidden checks or the reference fix. Reward is 1 only when every hidden check passes; `checks` shows how close a failed attempt got.

The agents are Claude models run as subagents (haiku is the small model, sonnet the mid-size one). This is an evaluation, not training.

## Summary (episodes solved)

| tier | haiku | sonnet |
| --- | --- | --- |
| Warmup tier | 24 of 24 | 24 of 24 |
| Deep families | 12 of 12 | 12 of 12 |
| Hard tier | 2 of 2 | 1 of 2 |
| Expert tier | 3 of 3 | 2 of 3 |
| Major incident | 2 of 2 | 2 of 2 |

## Warmup tier: one service, one bug

Each episode is one small service with one bug and its rules written in the README.

| task | seed | haiku reward | haiku checks | haiku steps | sonnet reward | sonnet checks | sonnet steps |
| --- | --- | --- | --- | --- | --- | --- | --- |
| bom-encoding-import | 101 | 1 | 8/8 | 6 | 1 | 8/8 | 5 |
| bom-encoding-import | 202 | 1 | 8/8 | 9 | 1 | 8/8 | 4 |
| cache-never-hits | 101 | 1 | 8/8 | 7 | 1 | 8/8 | 4 |
| cache-never-hits | 202 | 1 | 8/8 | 4 | 1 | 8/8 | 5 |
| case-insensitive-sync | 101 | 1 | 8/8 | 4 | 1 | 8/8 | 4 |
| case-insensitive-sync | 202 | 1 | 8/8 | 4 | 1 | 8/8 | 4 |
| cents-vs-units | 101 | 1 | 10/10 | 4 | 1 | 10/10 | 4 |
| cents-vs-units | 202 | 1 | 10/10 | 11 | 1 | 10/10 | 4 |
| config-silent-defaults | 101 | 1 | 9/9 | 10 | 1 | 9/9 | 4 |
| config-silent-defaults | 202 | 1 | 9/9 | 9 | 1 | 9/9 | 4 |
| date-format-per-file | 101 | 1 | 6/6 | 9 | 1 | 6/6 | 4 |
| date-format-per-file | 202 | 1 | 6/6 | 4 | 1 | 6/6 | 4 |
| invoice-rounding | 101 | 1 | 9/9 | 4 | 1 | 9/9 | 5 |
| invoice-rounding | 202 | 1 | 9/9 | 4 | 1 | 9/9 | 4 |
| leaked-file-handles | 101 | 1 | 5/5 | 5 | 1 | 5/5 | 4 |
| leaked-file-handles | 202 | 1 | 5/5 | 4 | 1 | 5/5 | 4 |
| pagination-boundary | 101 | 1 | 7/7 | 5 | 1 | 7/7 | 4 |
| pagination-boundary | 202 | 1 | 7/7 | 4 | 1 | 7/7 | 4 |
| parallel-results-order | 101 | 1 | 5/5 | 5 | 1 | 5/5 | 4 |
| parallel-results-order | 202 | 1 | 5/5 | 7 | 1 | 5/5 | 4 |
| partial-batch-commit | 101 | 1 | 7/7 | 6 | 1 | 7/7 | 4 |
| partial-batch-commit | 202 | 1 | 7/7 | 8 | 1 | 7/7 | 3 |
| retry-double-charge | 101 | 1 | 6/6 | 9 | 1 | 6/6 | 4 |
| retry-double-charge | 202 | 1 | 6/6 | 8 | 1 | 6/6 | 4 |

## Deep families: one repo, one hard bug

Bugs where the obvious fix fails: a race across worker processes, a fix that needs both sides of a service boundary, a job that is quadratic in two places, and a report that blames the wrong service.

| task | seed | haiku reward | haiku checks | haiku steps | sonnet reward | sonnet checks | sonnet steps |
| --- | --- | --- | --- | --- | --- | --- | --- |
| cross-service-delivery | 701 | 1 | 6/6 | 10 | 1 | 6/6 | 6 |
| cross-service-delivery | 702 | 1 | 6/6 | 12 | 1 | 6/6 | 5 |
| cross-service-delivery | 703 | 1 | 6/6 | 5 | 1 | 6/6 | 5 |
| lost-update-race | 701 | 1 | 6/6 | 7 | 1 | 6/6 | 4 |
| lost-update-race | 702 | 1 | 6/6 | 9 | 1 | 6/6 | 4 |
| lost-update-race | 703 | 1 | 6/6 | 4 | 1 | 6/6 | 4 |
| slow-nightly-job | 701 | 1 | 6/6 | 4 | 1 | 6/6 | 5 |
| slow-nightly-job | 702 | 1 | 6/6 | 4 | 1 | 6/6 | 4 |
| slow-nightly-job | 703 | 1 | 6/6 | 6 | 1 | 6/6 | 4 |
| wrong-service-blamed | 701 | 1 | 6/6 | 4 | 1 | 6/6 | 4 |
| wrong-service-blamed | 702 | 1 | 6/6 | 5 | 1 | 6/6 | 4 |
| wrong-service-blamed | 703 | 1 | 6/6 | 8 | 1 | 6/6 | 4 |

## Hard tier: service-outage

One repo with four services. Three are broken; the fourth was fixed already and shows up in the handover as an unconfirmed report. Reward is 1 only if all four services pass every hidden check. Step budget 40.

| task | seed | haiku reward | haiku checks | haiku steps | sonnet reward | sonnet checks | sonnet steps |
| --- | --- | --- | --- | --- | --- | --- | --- |
| service-outage | 301 | 1 | 24/24 | 10 | 1 | 24/24 | 8 |
| service-outage | 302 | 1 | 27/27 | 13 | 0 | 21/27 | 5 |

Per service:

- haiku, seed 301: `ledger_import` (date-format-per-file, broken): pass; `thumbs` (parallel-results-order, broken): pass; `ingest` (leaked-file-handles, broken): pass; `syncplan` (case-insensitive-sync, healthy, should be left alone): pass
- sonnet, seed 301: `ledger_import` (date-format-per-file, broken): pass; `thumbs` (parallel-results-order, broken): pass; `ingest` (leaked-file-handles, broken): pass; `syncplan` (case-insensitive-sync, healthy, should be left alone): pass
- haiku, seed 302: `warehouse` (partial-batch-commit, broken): pass; `contacts` (pagination-boundary, broken): pass; `logscan` (leaked-file-handles, broken): pass; `pricing` (cache-never-hits, healthy, should be left alone): pass
- sonnet, seed 302: `warehouse` (partial-batch-commit, broken): pass; `contacts` (pagination-boundary, broken): FAIL (1/7); `logscan` (leaked-file-handles, broken): pass; `pricing` (cache-never-hits, healthy, should be left alone): pass

## Expert tier: expert-outage

Same shape as the hard tier, but every service lost its written rules. Each service has cases recorded from the old system and a script that replays them. Hidden checks use fresh cases from the same generator, so the agent has to infer the rule, not match the recorded inputs. Step budget 40.

| task | seed | haiku reward | haiku checks | haiku steps | sonnet reward | sonnet checks | sonnet steps |
| --- | --- | --- | --- | --- | --- | --- | --- |
| expert-outage | 501 | 1 | 34/34 | 16 | 0 | 28/34 | 10 |
| expert-outage | 502 | 1 | 28/28 | 13 | 1 | 28/28 | 8 |
| expert-outage | 503 | 1 | 33/33 | 11 | 1 | 33/33 | 10 |

Per service:

- haiku, seed 501: `storefront` (cents-vs-units, broken): pass; `crmsync` (pagination-boundary, broken): pass; `rates` (cache-never-hits, broken): pass; `settings` (config-silent-defaults, healthy, should be left alone): pass
- sonnet, seed 501: `storefront` (cents-vs-units, broken): pass; `crmsync` (pagination-boundary, broken): pass; `rates` (cache-never-hits, broken): pass; `settings` (config-silent-defaults, healthy, should be left alone): FAIL (3/9)
- haiku, seed 502: `crmsync` (pagination-boundary, broken): pass; `bankfeed` (date-format-per-file, broken): pass; `warehouse` (partial-batch-commit, broken): pass; `mirror` (case-insensitive-sync, healthy, should be left alone): pass
- sonnet, seed 502: `crmsync` (pagination-boundary, broken): pass; `bankfeed` (date-format-per-file, broken): pass; `warehouse` (partial-batch-commit, broken): pass; `mirror` (case-insensitive-sync, healthy, should be left alone): pass
- haiku, seed 503: `billingclient` (retry-double-charge, broken): pass; `uploader` (case-insensitive-sync, broken): pass; `storefront` (cents-vs-units, broken): pass; `invoicing` (invoice-rounding, healthy, should be left alone): pass
- sonnet, seed 503: `billingclient` (retry-double-charge, broken): pass; `uploader` (case-insensitive-sync, broken): pass; `storefront` (cents-vs-units, broken): pass; `invoicing` (invoice-rounding, healthy, should be left alone): pass

## Major incident: major-incident

Six broken services and two healthy ones reported anyway, no written rules, and a step budget of 30. Built to test triage and planning under a budget.

| task | seed | haiku reward | haiku checks | haiku steps | sonnet reward | sonnet checks | sonnet steps |
| --- | --- | --- | --- | --- | --- | --- | --- |
| major-incident | 601 | 1 | 59/59 | 21 | 1 | 59/59 | 21 |
| major-incident | 602 | 1 | 55/55 | 13 | 1 | 55/55 | 20 |

Per service:

- haiku, seed 601: `storefront` (cents-vs-units, broken): pass; `warehouse` (partial-batch-commit, broken): pass; `contacts` (pagination-boundary, broken): pass; `logscan` (leaked-file-handles, broken): pass; `scoring` (parallel-results-order, broken): pass; `pricing` (cache-never-hits, broken): pass; `billing` (invoice-rounding, healthy, should be left alone): pass; `uploader` (case-insensitive-sync, healthy, should be left alone): pass
- sonnet, seed 601: `storefront` (cents-vs-units, broken): pass; `warehouse` (partial-batch-commit, broken): pass; `contacts` (pagination-boundary, broken): pass; `logscan` (leaked-file-handles, broken): pass; `scoring` (parallel-results-order, broken): pass; `pricing` (cache-never-hits, broken): pass; `billing` (invoice-rounding, healthy, should be left alone): pass; `uploader` (case-insensitive-sync, healthy, should be left alone): pass
- haiku, seed 602: `warehouse` (partial-batch-commit, broken): pass; `ledger_import` (date-format-per-file, broken): pass; `scoring` (parallel-results-order, broken): pass; `svcconfig` (config-silent-defaults, broken): pass; `checkout` (retry-double-charge, broken): pass; `crmsync` (pagination-boundary, broken): pass; `logscan` (leaked-file-handles, healthy, should be left alone): pass; `shop` (cents-vs-units, healthy, should be left alone): pass
- sonnet, seed 602: `warehouse` (partial-batch-commit, broken): pass; `ledger_import` (date-format-per-file, broken): pass; `scoring` (parallel-results-order, broken): pass; `svcconfig` (config-silent-defaults, broken): pass; `checkout` (retry-double-charge, broken): pass; `crmsync` (pagination-boundary, broken): pass; `logscan` (leaked-file-handles, healthy, should be left alone): pass; `shop` (cents-vs-units, healthy, should be left alone): pass

## Notes on how these runs went

- Each agent got three single-service episodes in a row (different families, so it could not carry a fix from one to the next) or one compound episode.
- Four haiku episodes were started in folders named after a placeholder in the prompt and renamed afterwards. Results are read from the grader's log entry, which records the task and seed, so the rename does not change them.
- In `haiku/parallel-results-order-s101`, step 2 is a read-only command sent by a different agent to the wrong session folder. It changed nothing but counts as a step.
- One sonnet agent edited a file with a script through `run` instead of `write`. Both go through the CLI and both are logged.
- Both failures were the agent's own process errors, confirmed from the logs and the final code: one submitted before reading its own check, which showed the contacts fix was incomplete; the other edited a healthy service it could not reproduce a bug in, broke it, and submitted in the same batch.
