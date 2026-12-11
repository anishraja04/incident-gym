# Agent results

Agents worked only through the command line tool, on seeds never used in calibration. They saw the problem report and the project. They did not see the hidden checks or the reference fix. Reward is 1 only when every hidden check passes; `checks` shows how close a failed attempt got.

The agents are Claude models run as subagents (haiku is the small model, sonnet the mid-size one). This is an evaluation, not training.

## Summary (episodes solved)

| tier | haiku | sonnet |
| --- | --- | --- |
| Warmup tier | 12 of 12 | 12 of 12 |
| Deep families | 3 of 4 | 4 of 4 |
| Hard tier | 2 of 2 | 2 of 2 |
| Expert tier | 3 of 3 | 3 of 3 |
| Major incident | 2 of 2 | 2 of 2 |

## Warmup tier: one service, one bug

Each episode is one small service with one bug and its rules written in the README.

| task | seed | haiku reward | haiku checks | haiku steps | sonnet reward | sonnet checks | sonnet steps |
| --- | --- | --- | --- | --- | --- | --- | --- |
| bom-encoding-import | 101 | 1 | 8/8 | 4 | not run |  |  |
| bom-encoding-import | 202 | not run |  |  | 1 | 8/8 | 4 |
| cache-never-hits | 101 | 1 | 6/6 | 4 | not run |  |  |
| cache-never-hits | 202 | not run |  |  | 1 | 6/6 | 4 |
| case-insensitive-sync | 101 | 1 | 8/8 | 7 | not run |  |  |
| case-insensitive-sync | 202 | not run |  |  | 1 | 8/8 | 4 |
| cents-vs-units | 101 | 1 | 10/10 | 4 | not run |  |  |
| cents-vs-units | 202 | not run |  |  | 1 | 10/10 | 4 |
| config-silent-defaults | 101 | 1 | 9/9 | 4 | not run |  |  |
| config-silent-defaults | 202 | not run |  |  | 1 | 9/9 | 3 |
| date-format-per-file | 101 | 1 | 6/6 | 4 | not run |  |  |
| date-format-per-file | 202 | not run |  |  | 1 | 6/6 | 4 |
| invoice-rounding | 101 | 1 | 8/8 | 4 | not run |  |  |
| invoice-rounding | 202 | not run |  |  | 1 | 8/8 | 5 |
| leaked-file-handles | 101 | 1 | 5/5 | 4 | not run |  |  |
| leaked-file-handles | 202 | not run |  |  | 1 | 5/5 | 4 |
| pagination-boundary | 101 | 1 | 7/7 | 4 | not run |  |  |
| pagination-boundary | 202 | not run |  |  | 1 | 7/7 | 4 |
| parallel-results-order | 101 | 1 | 5/5 | 4 | not run |  |  |
| parallel-results-order | 202 | not run |  |  | 1 | 5/5 | 4 |
| partial-batch-commit | 101 | 1 | 7/7 | 4 | not run |  |  |
| partial-batch-commit | 202 | not run |  |  | 1 | 7/7 | 3 |
| retry-double-charge | 101 | 1 | 6/6 | 4 | not run |  |  |
| retry-double-charge | 202 | not run |  |  | 1 | 6/6 | 4 |

## Deep families: one repo, one hard bug

Bugs where the obvious fix fails: a race across worker processes, a fix that needs both sides of a service boundary, a job that is quadratic in two places, and a report that blames the wrong service.

| task | seed | haiku reward | haiku checks | haiku steps | sonnet reward | sonnet checks | sonnet steps |
| --- | --- | --- | --- | --- | --- | --- | --- |
| cross-service-delivery | 701 | 0 | 0/6 | 6 | 1 | 6/6 | 5 |
| lost-update-race | 701 | 1 | 6/6 | 5 | 1 | 6/6 | 4 |
| slow-nightly-job | 701 | 1 | 6/6 | 4 | 1 | 6/6 | 4 |
| wrong-service-blamed | 701 | 1 | 6/6 | 4 | 1 | 6/6 | 4 |

## Hard tier: service-outage

One repo with four services. Three are broken; the fourth was fixed already and shows up in the handover as an unconfirmed report. Reward is 1 only if all four services pass every hidden check. Step budget 40.

| task | seed | haiku reward | haiku checks | haiku steps | sonnet reward | sonnet checks | sonnet steps |
| --- | --- | --- | --- | --- | --- | --- | --- |
| service-outage | 301 | 1 | 24/24 | 12 | 1 | 24/24 | 9 |
| service-outage | 302 | 1 | 25/25 | 9 | 1 | 25/25 | 10 |

Per service:

- haiku, seed 301: `ledger_import` (date-format-per-file, broken): pass; `thumbs` (parallel-results-order, broken): pass; `ingest` (leaked-file-handles, broken): pass; `syncplan` (case-insensitive-sync, healthy, should be left alone): pass
- sonnet, seed 301: `ledger_import` (date-format-per-file, broken): pass; `thumbs` (parallel-results-order, broken): pass; `ingest` (leaked-file-handles, broken): pass; `syncplan` (case-insensitive-sync, healthy, should be left alone): pass
- haiku, seed 302: `warehouse` (partial-batch-commit, broken): pass; `contacts` (pagination-boundary, broken): pass; `logscan` (leaked-file-handles, broken): pass; `pricing` (cache-never-hits, healthy, should be left alone): pass
- sonnet, seed 302: `warehouse` (partial-batch-commit, broken): pass; `contacts` (pagination-boundary, broken): pass; `logscan` (leaked-file-handles, broken): pass; `pricing` (cache-never-hits, healthy, should be left alone): pass

## Expert tier: expert-outage

Same shape as the hard tier, but every service lost its written rules. Each service has cases recorded from the old system and a script that replays them. Hidden checks use fresh cases from the same generator, so the agent has to infer the rule, not match the recorded inputs. Step budget 40.

| task | seed | haiku reward | haiku checks | haiku steps | sonnet reward | sonnet checks | sonnet steps |
| --- | --- | --- | --- | --- | --- | --- | --- |
| expert-outage | 501 | 1 | 32/32 | 11 | 1 | 32/32 | 11 |
| expert-outage | 502 | 1 | 28/28 | 13 | 1 | 28/28 | 10 |
| expert-outage | 503 | 1 | 32/32 | 10 | 1 | 32/32 | 9 |

Per service:

- haiku, seed 501: `storefront` (cents-vs-units, broken): pass; `crmsync` (pagination-boundary, broken): pass; `rates` (cache-never-hits, broken): pass; `settings` (config-silent-defaults, healthy, should be left alone): pass
- sonnet, seed 501: `storefront` (cents-vs-units, broken): pass; `crmsync` (pagination-boundary, broken): pass; `rates` (cache-never-hits, broken): pass; `settings` (config-silent-defaults, healthy, should be left alone): pass
- haiku, seed 502: `crmsync` (pagination-boundary, broken): pass; `bankfeed` (date-format-per-file, broken): pass; `warehouse` (partial-batch-commit, broken): pass; `mirror` (case-insensitive-sync, healthy, should be left alone): pass
- sonnet, seed 502: `crmsync` (pagination-boundary, broken): pass; `bankfeed` (date-format-per-file, broken): pass; `warehouse` (partial-batch-commit, broken): pass; `mirror` (case-insensitive-sync, healthy, should be left alone): pass
- haiku, seed 503: `billingclient` (retry-double-charge, broken): pass; `uploader` (case-insensitive-sync, broken): pass; `storefront` (cents-vs-units, broken): pass; `invoicing` (invoice-rounding, healthy, should be left alone): pass
- sonnet, seed 503: `billingclient` (retry-double-charge, broken): pass; `uploader` (case-insensitive-sync, broken): pass; `storefront` (cents-vs-units, broken): pass; `invoicing` (invoice-rounding, healthy, should be left alone): pass

## Major incident: major-incident

Six broken services and two healthy ones reported anyway, no written rules, and a step budget of 30. Built to test triage and planning under a budget.

| task | seed | haiku reward | haiku checks | haiku steps | sonnet reward | sonnet checks | sonnet steps |
| --- | --- | --- | --- | --- | --- | --- | --- |
| major-incident | 601 | 1 | 58/58 | 23 | 1 | 58/58 | 13 |
| major-incident | 602 | 1 | 55/55 | 14 | 1 | 55/55 | 11 |

Per service:

- haiku, seed 601: `storefront` (cents-vs-units, broken): pass; `warehouse` (partial-batch-commit, broken): pass; `contacts` (pagination-boundary, broken): pass; `logscan` (leaked-file-handles, broken): pass; `scoring` (parallel-results-order, broken): pass; `pricing` (cache-never-hits, broken): pass; `billing` (invoice-rounding, healthy, should be left alone): pass; `uploader` (case-insensitive-sync, healthy, should be left alone): pass
- sonnet, seed 601: `storefront` (cents-vs-units, broken): pass; `warehouse` (partial-batch-commit, broken): pass; `contacts` (pagination-boundary, broken): pass; `logscan` (leaked-file-handles, broken): pass; `scoring` (parallel-results-order, broken): pass; `pricing` (cache-never-hits, broken): pass; `billing` (invoice-rounding, healthy, should be left alone): pass; `uploader` (case-insensitive-sync, healthy, should be left alone): pass
- haiku, seed 602: `warehouse` (partial-batch-commit, broken): pass; `ledger_import` (date-format-per-file, broken): pass; `scoring` (parallel-results-order, broken): pass; `svcconfig` (config-silent-defaults, broken): pass; `checkout` (retry-double-charge, broken): pass; `crmsync` (pagination-boundary, broken): pass; `logscan` (leaked-file-handles, healthy, should be left alone): pass; `shop` (cents-vs-units, healthy, should be left alone): pass
- sonnet, seed 602: `warehouse` (partial-batch-commit, broken): pass; `ledger_import` (date-format-per-file, broken): pass; `scoring` (parallel-results-order, broken): pass; `svcconfig` (config-silent-defaults, broken): pass; `checkout` (retry-double-charge, broken): pass; `crmsync` (pagination-boundary, broken): pass; `logscan` (leaked-file-handles, healthy, should be left alone): pass; `shop` (cents-vs-units, healthy, should be left alone): pass
