# Tasks

Each task is a small Python project with one real bug. The project's own tests pass, so the bug is only visible through the user's report and the spec in its README. Every seed changes the package name, data, defaults and the hidden checks.

| id | category | difficulty | what the user sees | tempting wrong fix (scores 0) |
| --- | --- | --- | --- | --- |
| `bom-encoding-import` | platform | medium | Regional totals are wrong for files exported from Excel | Open the file as `utf-8-sig`. The BOM goes away; UTF-16 files and quoted fields still break. |
| `cache-never-hits` | resource | hard | Pricing service memory keeps growing and the backend is overloaded | Bound the cache size. Memory stops growing, but the cache still never hits. |
| `case-insensitive-sync` | platform | medium | Files overwrite each other after upload | Call lower() on every path. Unicode forms and Windows separators still collide. |
| `cents-vs-units` | integration | easy | Every order gets free shipping and the bulk discount | Convert the subtotal to rupees. Thresholds now work, but every amount returned is wrong. |
| `config-silent-defaults` | error-handling | easy | Service starts with default settings despite a config file | Remove the try/except. Errors are no longer hidden, but a missing file now crashes and bad values give no line number. |
| `date-format-per-file` | data-correctness | medium | Monthly totals do not match the customer's records | Switch every file to DD/MM. Files that declare MM/DD are now wrong instead. |
| `invoice-rounding` | data-correctness | medium | Invoice totals are off by one minor unit | Exact decimals and half-up rounding, but only once, on the total. |
| `leaked-file-handles` | resource | medium | Log scan crashes and the worker runs out of file handles | Catch the error and carry on. Handles still leak and partial counts slip through. |
| `pagination-boundary` | integration | medium | Contact sync has duplicates and missing contacts | Start at page 1. The duplicates go away; contacts after a short page are still lost. |
| `parallel-results-order` | concurrency | medium | Batch results are attached to the wrong items | Keep input order with pool.map, which still loses the whole batch on one failure. |
| `partial-batch-commit` | error-handling | medium | Stock import leaves half a batch behind after an error | Skip bad rows and keep going. No crash, but the batch is no longer all or nothing. |
| `retry-double-charge` | concurrency | medium | Customers are charged twice after a slow payment | Stop retrying. No more double charges, but every transient timeout now loses the sale. |
| `lost-update-race` | concurrency | hard | Flash sale oversold and a restock went missing | Add a threading.Lock. Calls inside one process are safe; other worker processes still race. |
| `cross-service-delivery` | distributed | hard | Orders missing from the ledger or booked twice | Keep one event id across retries but leave the consumer alone. Retransmits still book twice. |
| `slow-nightly-job` | performance | hard | Nightly sessions job takes hours since traffic grew | Use a set in dedupe. That loop gets fast; the backward scan is still quadratic. |
| `wrong-service-blamed` | distributed | hard | Daily report puts late orders on the wrong day | Parse timestamps correctly inside the report only. The SLA checker, on the shared parser, stays wrong. |
| `cursor-pagination-ties` | data-consistency | expert | Export misses events after a bulk import | Use `<=` on the timestamp cursor. Tied events now repeat and a long tie never ends; a (ts, id) cursor that drops old plain-number cursors also fails. |
| `shared-settings-mutation` | state | expert | Promo discount sticks to every later quote | Copy the settings in the promo handler. The regional tax and the tier report still change shared settings; a deep copy in get_settings alone loses admin overrides. |
| `chunked-utf8-stream` | platform | expert | Partner feed import garbles names and splits rows | Join all chunks before decoding. The text is right but nothing streams; splitlines() or a per-chunk CR check still break rows. |
| `transfer-deadlock` | concurrency | expert | Nightly settlement hangs | One lock for the whole bank. No deadlock, but unrelated transfers no longer run in parallel; ordered locks without the self-transfer case still hang. |

## Compound tiers

These reuse the single-service families above. Each seed picks a different set of services.

| id | services | rules given | step budget | what it adds |
| --- | --- | --- | --- | --- |
| `service-outage` | 3 broken, 1 healthy | README per service | 40 | triage across services; a healthy service is reported anyway and must not be broken |
| `expert-outage` | 3 broken, 1 healthy | none; recorded cases and a replay script | 40 | the rule has to be inferred from cases; hidden checks use fresh cases |
| `major-incident` | 6 broken, 2 healthy | none; recorded cases and a replay script | 30 | scale and planning under a budget |
