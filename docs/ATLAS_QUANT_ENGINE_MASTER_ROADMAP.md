# ATLAS Quant Engine — Master Roadmap

**Document:** Master roadmap and architecture decisions  
**Version:** 1.0  
**Last updated:** 2026-11-28  
**Status:** Living design document; roadmap decisions recorded, implementation remains staged  
**Repository:** `exchangecurrency11/ATLAS-Quant-Engine`

> This document is the durable project reference for future ATLAS work sessions. Read it before proposing or making architectural changes. Update it when a decision is explicitly changed or a milestone is completed.

---

## 1. Product vision

ATLAS Quant Engine is intended to become a **multi-asset quantitative market-analysis engine**, not a BTC/SOL-only analysis script.

The current BTC/SOL pipeline is the initial engineering and validation environment. It is not the final product boundary.

Target asset classes include:

- **Cryptocurrency:** BTC, ETH, SOL and additional supported instruments.
- **FX / currencies:** major and minor currency pairs.
- **Commodities:** precious metals, energy, agricultural and industrial commodities.
- **Equities:** individual shares across supported exchanges.
- **Indices:** broad-market and sector indices.
- **Futures and other derivatives:** subject to contract metadata, expiry/roll rules, venue and data-provider support.

The long-term goal is one coherent platform that can collect, validate, analyze, compare and monitor instruments across these markets while respecting each market's data conventions.

## 2. Core architecture decisions

These are the currently agreed design principles. They are not permission to bypass the staged review and acceptance gates below.

### 2.1 One logical canonical data universe; independent data lanes

ATLAS should expose one logical canonical market-data layer, but it must **not** depend on one all-or-nothing global collection job.

- Each instrument has an independent ingestion and health state.
- Each instrument/timeframe is validated independently where the market and analysis semantics allow it.
- A BTC, ETH, SOL, commodity, FX pair or equity failure must not automatically block unrelated instruments.
- A failure in one timeframe must not automatically block other valid timeframes for the same instrument.
- Only the failed instrument/timeframe partition is retried or recovered.
- The latest known-good record may be retained, but it must be explicitly marked stale; it must never be presented as current.
- Analyses and signals that require several instruments may run only when all required inputs satisfy their freshness and integrity rules.

The canonical layer is logically unified. Its physical storage may later be partitioned by asset class, venue, instrument or timeframe for scale. A single large JSON file is not a permanent storage requirement.

### 2.2 One standard, market-aware adapters

Use a common internal data contract, with separate provider and market adapters.

The common contract should carry, at minimum:

- Stable instrument identifier and asset class.
- Venue/provider and source identity.
- Timeframe and candle open/close timestamps.
- OHLCV values with explicit units/semantics.
- Source retrieval time and source-data version/hash.
- Validation status and freshness status.
- Market-calendar / session context where applicable.
- Contract identity and expiry/roll metadata where applicable.

Do not assume every market is a 24/7 crypto market. Equities, FX, commodities, indices and futures have different sessions, holidays, time zones, contract definitions and adjustment requirements.

### 2.3 Controlled publication and provenance

- Use a controlled publisher for canonical outputs; avoid multiple uncontrolled writers to the same canonical files.
- Every published analysis result must be traceable to the exact immutable input snapshot, source metadata and calculation version used to create it.
- A timestamp match alone is not proof that two OHLCV datasets are identical.
- Where two outputs are derived from the same input snapshot, their provenance must point to the same snapshot/hash.
- A publication candidate must be validated before it can replace the last known-good publication.
- If validation or calculation fails, retain the previous valid publication.
- If the remote Git branch advances during calculation, do not blindly rebase or push a stale candidate. Fetch the new base, revalidate/recalculate against it, and retry only within a bounded policy.
- Identical inputs and calculation versions should be idempotent and should not create unnecessary commits.

### 2.4 Freshness and partial availability

The canonical dataset must distinguish at least:

- **READY / FRESH:** validated and current for the relevant market/timeframe.
- **STALE:** last known-good data retained, but not current.
- **MISSING:** no valid record exists.
- **INVALID:** data was received but failed validation.
- **DELAYED / UNAVAILABLE:** provider or transport has not supplied the expected data within the allowed window.

Exact enum names may be adapted to existing consumer contracts. The semantics must remain explicit.

Partial availability is allowed at the instrument/timeframe level. It must not be disguised as a fully synchronized snapshot. Cross-asset calculations must declare which inputs are required and enforce their own freshness gates.

### 2.5 Preserve existing research and safety boundaries

- V7, V9.1 and V9.2 research/paper strategy logic is outside the initial P0 publication-integrity scope.
- Existing paper-only restrictions, no-broker-order safeguards, notification boundaries and immutable research-record rules must be preserved.
- Do not modify strategy semantics, paper-account logic, production alerts or trading behavior as an incidental part of data-platform work.
- No live order execution is part of this roadmap unless explicitly approved as a separate future project.

---

## 3. Current baseline (as inspected on 2026-11-28)

This section records the known starting point, not a claim that every live service or workflow has been independently audited.

- The current initial market-data / market-structure implementation is centered on Binance perpetual BTC and SOL data sourced through the existing Coinalyze / Cloudflare Worker path.
- The inspected BTC/SOL structure builder processes 1H, 4H and Daily history and expects six symbol/timeframe groups.
- The current structure builder checks the latest close timestamp against the published market snapshot, but the inspected code does not yet prove full candle-by-candle OHLCV equality between the history inputs and the published market-data records.
- The inspected market-structure module is currently BTC/SOL-oriented. ETH and the wider asset universe are future expansion, not assumed to be implemented by the current P0 code.
- Separate V7, V9.1 and V9.2 research workflows/branches exist. They must remain outside P0 strategy changes.
- E5G, E5H and E5I provide health/recovery/dispatch functions. Their existing bounded retries, workflow allowlists, concurrency and paper-only safeguards must be preserved unless a separately reviewed change is approved.
- V9.2 BTC/SOL and ETH workflows were observed using a shared concurrency group for their combined paper-account outputs. Preserve this protection.
- V9.1 BTC/SOL and ETH workflows use separate concurrency groups while writing to the same research branch but separate output folders. Keep this as a monitored Git race/rebase risk; do not change the groups without a specific concurrency analysis.
- A V9.1 ETH scoreboard path was rechecked and found consistent between its read and `git add` operations.

### 3.1 Repository and working-state snapshot

At the time this document was written:

- Repository: `exchangecurrency11/ATLAS-Quant-Engine`
- Default branch: `main`
- Remote `main` observed at: `e3f11234ec25ff5eafea33158e9652758b85cefa` (2026-11-27 23:04:33 UTC)
- A local P0 worktree was reported at: `C:/Users/HOME/.atlas-ai-duo/worktrees/atlas-quant-engine-ai-duo-20261123-211942-71d632`
- That local worktree was based on: `2b641d007324a48bb39b9addb83f38f562594cfb`
- Its reported uncommitted files were:
  - Modified: `.github/workflows/publish-market-structure.yml`
  - Modified: `.github/workflows/test-market-structure.yml`
  - Added: `scripts/market_structure_publish.py`
  - Added: `tests/test_market_structure_publish.py`

**Important:** The local P0 worktree base is behind the remote `main` SHA recorded above. Before integrating or publishing any P0 work, inspect the current remote branch, compare the worktree and its base, and reconcile safely. Do not assume the local worktree is current.

At the time of this snapshot, the P0 publisher and builder had been inspected, but the full 515-line P0 test file had not yet been reviewed and the complete P0 test suite had not yet been reported as passing. No P0 merge or production deployment is implied by this roadmap.

---

## 4. Phased roadmap

## P0 — Publication integrity and safe recovery foundation

**Goal:** Make the existing BTC/SOL publication path reproducible, provenance-aware and safe before expanding its scope.

### P0-A — One immutable input per publication unit

- Define the canonical immutable OHLCV input snapshot used for a publication.
- Bind each instrument/timeframe result to its exact input content hash, source identity, close time and calculation version.
- Ensure Market Data and Market Structure results that claim to describe the same candles are calculated from the same exact OHLCV content, not merely matching close timestamps.
- Compare OHLCV values candle by candle where both paths currently exist.
- Validate numeric types, finite values, OHLC relationships, non-negative volume, timestamps, duplicates and missing-candle continuity.
- Keep the publication unit independent enough that an unrelated instrument/timeframe failure does not block healthy lanes.

### P0-B — Atomic and guarded publication

- Preserve the existing JSON consumer contract during the first migration.
- Validate all outputs for a publication unit before replacing its last known-good state.
- Publish related canonical outputs from the same input snapshot in one controlled Git transaction/commit where the existing deployment design permits it.
- A failed validation or incomplete calculation must not publish a half-updated output pair.
- Preserve unchanged-content/no-unnecessary-commit behavior.
- Pin the calculation base and relevant source blobs.
- If remote `main` advances, stop the stale candidate; fetch and recalculate against the new base rather than blindly rebasing old calculations.
- Keep the change scope restricted to intended output paths.

### P0-C — Independent recovery without cross-asset blockage

- Retain the single logical canonical dataset.
- Retry the failed instrument/timeframe lane independently with bounded attempts and time windows.
- Preserve last known-good data with an explicit stale state when a refresh fails.
- Do not allow stale or invalid inputs into analyses that require fresh data.
- Keep unrelated healthy lanes publishable.
- Maintain one controlled publisher to serialize canonical writes and avoid lost updates.

### P0-D — Tests and acceptance gates

Required tests include:

1. Identical input and calculation version produce no unnecessary new commit.
2. A single-candle OHLCV mismatch is rejected even when close timestamps match.
3. Missing, duplicate, malformed, non-finite, negative-volume and invalid-OHLC records are rejected.
4. Missing candle continuity is detected according to the relevant market calendar.
5. A failure in one instrument/timeframe does not overwrite or block unrelated healthy records.
6. A stale last-known-good record remains clearly stale and cannot be used as fresh input.
7. Failure while building any related output preserves the previous valid publication.
8. A remote branch advance causes a fresh-base validation/recalculation, not a stale rebase/push.
9. Concurrent publication attempts cannot silently lose a valid update.
10. Existing consumers and workflow contracts remain compatible.

**P0 completion gate:** Reproducible outputs tied to exact input hashes; safe failure behavior; no partial/corrupt publication; tests passing; no change to V7–V9.2 strategy or paper-account semantics.

## P1 — Canonical multi-asset data contract and instrument registry

**Goal:** Generalize the data model beyond the current BTC/SOL implementation.

- Define stable instrument IDs, asset classes, venues, quote/base currencies, contract specifications and provider mappings.
- Add per-instrument and per-timeframe freshness/health state.
- Version the canonical schema and provide a compatibility/migration plan for existing JSON consumers.
- Introduce market calendars, sessions, holidays, time zones and asset-specific candle-close rules.
- Add ETH as an explicit expansion target after the shared contract and compatibility tests are approved.
- Support partial updates without implying that the entire universe was refreshed at one instant.
- Define data-quality and source-precedence policies.

**P1 completion gate:** A new supported instrument can be registered and validated without changing unrelated instrument pipelines or hard-coding its identity into shared analysis logic.

## P2 — Provider adapters and resilient ingestion

**Goal:** Add asset-class-aware data acquisition and recovery.

- Separate provider adapters from canonical normalization and analysis.
- Add provider health, latency, quota/rate-limit and error observability.
- Implement bounded retries, backoff, caching and recovery windows.
- Define primary/fallback provider policy; fallback data must pass the same canonical validation and carry its own provenance.
- Support instrument-specific and timeframe-specific recovery.
- Handle exchange sessions, market holidays, futures expiry/roll and adjusted/unadjusted series as explicit domain rules.
- Avoid unnecessary repeated provider calls; measure quota use and latency before selecting cache windows.

**P2 completion gate:** A provider outage or bad response affects only the dependent instruments/lanes, and a fallback is never silently treated as identical to the primary source.

## P3 — Shared quantitative analysis and asset-specific modules

**Goal:** Reuse common analysis capabilities without assuming every market behaves like crypto.

- Shared OHLCV indicators and time-series primitives.
- Market structure: swings, BOS/CHoCH, FVG, candidate order blocks and liquidity estimates, with clear heuristic labeling.
- Supply/demand mapping and multi-timeframe context.
- Trend, momentum, volatility and regime analysis.
- Asset-class-specific rules for sessions, contract rolls, corporate actions and market microstructure where supported.
- Cross-asset relationships and relative-strength analysis.
- Explicit freshness/provenance requirements for every analysis and signal.
- Research/paper evaluation separated from production analysis outputs.

**P3 completion gate:** The same analysis framework can operate on different asset classes through explicit adapters/rules, with tests that prevent crypto-specific assumptions from leaking into other markets.

## P4 — Quant intelligence, monitoring and application experience

**Goal:** Turn the engine into an observable, usable multi-asset platform.

- Unified market and instrument dashboards.
- Data-health, source-latency, publication and recovery monitoring.
- Explainable analysis cards and signal/alert history.
- Cross-asset watchlists, scans and comparative views.
- Configurable alerts with explicit freshness and confidence gates.
- Research/paper performance reporting and audit trails.
- Application/API packaging after core data and analysis contracts stabilize.
- Operational controls, permissions and deployment safeguards.

**P4 completion gate:** Users can monitor supported markets from one application while every displayed value and analysis remains traceable to source, timestamp, validation and calculation version.

---

## 5. Non-negotiable engineering guardrails

1. **No silent stale data:** old data must be visibly stale and excluded from fresh-data decisions.
2. **No false synchronization:** matching timestamps alone do not prove matching candle content.
3. **No global failure coupling:** one instrument/timeframe outage must not stop unrelated healthy lanes.
4. **No blind stale rebase:** a candidate calculated from an old base must be recalculated against the new base.
5. **No partial publication:** related outputs must pass validation before the publication transaction is accepted.
6. **No uncontrolled writers:** canonical writes must be serialized or use an equivalent race-safe compare-and-swap protocol.
7. **No hidden strategy changes:** P0 data work must not alter V7–V9.2 strategy or paper-account logic.
8. **No live orders:** paper-only and no-broker-order safeguards remain in force.
9. **No provider assumptions:** market calendars, contract metadata and source semantics must be explicit.
10. **No premature scale claims:** performance and provider capacity must be measured before broad universe expansion.

## 6. Working protocol for future ChatGPT sessions

At the start of a new ATLAS conversation:

1. Read this document first: `docs/ATLAS_QUANT_ENGINE_MASTER_ROADMAP.md`.
2. Read the current repository state and the latest remote `main` SHA; do not rely on the historical SHA in this document.
3. Inspect the current P0 worktree/branch and its uncommitted changes before suggesting commands.
4. Confirm which roadmap phase and acceptance gate is active.
5. Keep implementation isolated from `main` until tests and review pass.
6. Update this document when a decision changes, a risk is resolved or a milestone is completed.
7. Record actual evidence (commit SHA, test command/results, workflow run or review) when marking a task complete. Do not mark a task complete based only on intention or a successful dispatch request.

### Current next actions

- Finish reviewing `scripts/market_structure_publish.py`, `build_market_structure.py` and `market_structure.py` together as one provenance chain.
- Review all of `tests/test_market_structure_publish.py` and identify missing acceptance tests.
- Reconcile the local P0 worktree with the current remote `main` before any integration attempt.
- Revise the P0 design around independent instrument/timeframe lanes inside one logical canonical data universe.
- Implement and test only within the isolated P0 worktree; do not push to `main` or deploy until explicitly reviewed and approved.

---

## 7. Decision log

| ID | Decision | Rationale |
|---|---|---|
| ADR-001 | ATLAS is a multi-asset quant engine, not a BTC/SOL-only tool. | BTC/SOL is the initial validation scope; the product target includes crypto, FX, commodities, equities, indices and derivatives. |
| ADR-002 | One logical canonical data universe with independent instrument/timeframe lanes. | Keep a unified view without allowing one failed instrument or timeframe to block unrelated data. |
| ADR-003 | Retain last known-good data only with explicit stale status. | Preserve continuity without presenting old data as current. |
| ADR-004 | Cross-asset analysis has stricter freshness gates than independent single-instrument analysis. | Prevent incomplete or asynchronous inputs from producing misleading combined signals. |
| ADR-005 | Use one controlled canonical publisher and provenance-linked publication transactions. | Prevent races, mixed-source outputs and partial publication. |
| ADR-006 | P0 improves current BTC/SOL integrity while keeping the design reusable for more asset classes. | Avoid premature expansion and avoid rebuilding the architecture later. |
| ADR-007 | Existing V7–V9.2 strategy/paper logic and no-order safeguards remain out of P0 scope. | Keep data-platform hardening separate from research-strategy changes. |
| ADR-008 | Keep `main` untouched during isolated P0 development until review and acceptance gates pass. | Protect the active data and research system. |

---

**End of roadmap — update this file as the project evolves.**


---

## 8. Session checkpoint — 2026-11-28

This checkpoint records the latest important developments discussed after Roadmap v1.0 was created. It is an evidence/status note, not a claim that the local machine was independently inspected during this update.

### 8.1 Roadmap persistence

- The user explicitly requested that every important ATLAS development, architecture decision, risk and next action be recorded here so a new chat can resume without relying on chat history.
- The roadmap was created on the isolated branch `docs/atlas-quant-engine-roadmap`.
- The repository README on that branch now links to this roadmap and states the multi-asset product vision.
- The documentation branch is separate from `main`; no roadmap merge to `main` has been performed.
- The latest remote `main` head was rechecked on 2026-11-28 and remained `e3f11234ec25ff5eafea33158e9652758b85cefa` (commit: `Update BTC SOL market structure data`).
- The roadmap/documentation branch latest commit after README update was `a4eee8e238eabf8ebac4b627b60cbcf98839d3e0`.

### 8.2 Latest reported P0 local worktree state

The following was supplied by the user from Windows PowerShell on 2026-11-27. It has not been re-inspected on the user's computer since that report:

- Main local clone: `C:/Users/HOME/atlas-quant-engine-ai-duo`
- P0 worktree: `C:/Users/HOME/.atlas-ai-duo/worktrees/atlas-quant-engine-ai-duo-20261123-211942-71d632`
- P0 branch: `ai/duo-20261123-211942-71d632`
- P0 worktree base: `2b641d007324a48bb39b9addb83f38f562594cfb`
- Reported working-tree paths:
  - Modified: `.github/workflows/publish-market-structure.yml`
  - Modified: `.github/workflows/test-market-structure.yml`
  - Added: `scripts/market_structure_publish.py`
  - Added: `tests/test_market_structure_publish.py`
- Reported patch summary: 715 insertions and 18 deletions across four paths.
- `git diff --check` showed no whitespace-error diagnostics; it emitted LF-to-CRLF line-ending warnings.
- The local P0 base `2b641d...` is behind the remote `main` head `e3f112...` observed on 2026-11-28. This discrepancy must be reconciled before any integration. Do not assume the worktree is based on current `main`.
- No completed P0 test-suite result, PR, merge or deployment was evidenced in the supplied logs.

### 8.3 Code review findings and open gaps

The user supplied the contents of `scripts/market_structure_publish.py` and `build_market_structure.py` for review.

Observed strengths in the proposed publisher:

- Pins the Git blobs for `market_data.json`, `build_market_structure.py` and `market_structure.py` to the build base.
- Checks that the working copies match the pinned blobs before and after calculation.
- Hashes the history input files before calculation and rejects changes during calculation.
- Builds a candidate commit intended to change only `market_structure_data.json`.
- Fetches remote `main` and stops if the base or pinned source blobs changed.
- Uses a pre-push check to verify the candidate's parent/destination and recheck closure consistency.

Important gaps to close before P0 acceptance:

1. The supplied builder currently expects all six BTC/SOL × 1H/4H/Daily groups together. This all-six requirement is incompatible with the agreed independent-lane failure isolation if retained as the only publication gate.
2. The supplied builder checks the latest close timestamp in the downloaded history against `market_data.json`, but does not prove candle-by-candle equality of OHLCV contents. Matching close timestamps alone are insufficient provenance.
3. The current builder and market-structure logic are BTC/SOL-specific. That is acceptable as a first P0 validation scope only if the data contract and publication design are not permanently hard-coded to those symbols.
4. The complete `tests/test_market_structure_publish.py` (reported as 515 lines) and full workflow diffs still require review.
5. Test execution and acceptance evidence are still outstanding in the supplied record.

### 8.4 Current agreed architecture clarification

The user confirmed the desired model:

- One logical canonical ATLAS data universe.
- Independent collection, validation, retry and health state for each instrument/timeframe lane.
- A fault in one lane must not block healthy BTC, ETH, SOL or future asset-class lanes.
- Last-known-good data may be retained only with an explicit stale marker and must not pass a freshness gate.
- A unified file or logical dataset must not become a global all-or-nothing refresh barrier.
- Canonical writes still need a controlled, race-safe publisher/transaction mechanism so independent lane updates cannot overwrite each other.
- This architecture must scale beyond crypto to FX, commodities, equities, indices and supported derivatives.

### 8.5 Immediate next work — P0 remains active

Do these in order; do not jump to P1 yet:

1. Re-open and review the full P0 test file, both workflow diffs, `market_structure.py`, `build_market_structure.py` and `scripts/market_structure_publish.py` as one end-to-end data/provenance chain.
2. Add or confirm tests for exact candle OHLCV equality, stale/missing/invalid lane behavior, one-lane failure isolation, concurrent publication and safe recovery.
3. Decide the smallest compatible P0 implementation that preserves existing BTC/SOL consumers while removing the global six-group failure dependency.
4. Reconcile the P0 worktree against the current remote `main` SHA. Prefer a fresh isolated worktree from current `main` and selectively reapply/review the P0 patch if the old base cannot be safely reconciled. Never blindly rebase a candidate calculated from stale inputs.
5. Run the full relevant test suite and record exact commands/results.
6. Only after review and explicit approval, prepare a PR or controlled integration. Keep `main`, active research workflows and deployments untouched until then.

**Current phase:** P0 — publication integrity, exact provenance and independent-lane recovery.  
**Current state:** design agreed; isolated implementation under review; tests and safe base reconciliation pending.  
**Next checkpoint:** full P0 test/workflow review and fresh-base reconciliation.


### 8.6 Initial review of P0 publisher tests — first 180 lines received

On 2026-11-28, the user supplied lines 1–180 of the local `tests/test_market_structure_publish.py` from the P0 worktree. Only this excerpt has been reviewed so far; conclusions below are limited to the supplied lines.

**Coverage visible in lines 1–180:**

- Closure validation tests require JSON boolean `ok: true`, UTC closure formats, all six BTC/SOL × 1H/4H/Daily groups, unique/valid rows, READY statuses and matching latest close times.
- Negative cases cover malformed JSON, missing/duplicate/extra rows, invalid fields, non-UTC timestamps, stale/mismatched closes and invalid pre-push hook input.
- Workflow source tests assert use of `scripts/market_structure_publish.py`, absence of direct `git push` in the workflow, main-branch event restrictions and read-only `contents: read` permissions for the test workflow.

**Review observations / limitations:**

- The visible `snapshots()` fixtures model only the six hard-coded BTC/SOL groups.
- The visible closure tests compare the market and structure close timestamps; they do not compare individual OHLCV candle values.
- Independent instrument/timeframe lane failure isolation is not demonstrated in the supplied excerpt.
- The file continues with `PublicationTests` after line 180, so no claim is made that the complete test file lacks publication, concurrency or recovery tests until the remaining sections are reviewed.
- The complete test suite has not yet been reported as executed successfully.

**Next review action:** Obtain lines 181–360, then the remainder of `tests/test_market_structure_publish.py`. Review the rest of `scripts/market_structure_publish.py`, `build_market_structure.py`, `market_structure.py` and both workflow diffs as one chain before recommending implementation changes.


### 8.7 P0 publisher test review — second excerpt received (lines 181–360)

On 2026-11-28, the user supplied the next excerpt from `tests/test_market_structure_publish.py`. The same excerpt was pasted twice in the chat; it is treated as one review input. The received text starts at line 181 and is truncated partway through `test_publication_and_unchanged_output`; no conclusions are made about later lines.

**Coverage visible in this excerpt:**

- Builds a temporary local Git repository and bare remote for isolated publication tests.
- Creates fixture copies of the pinned builder and market-structure source files and a six-group market-data snapshot.
- Generates separate 1H, 4H and Daily history fixtures containing 250 candles per configured symbol/timeframe.
- Runs the CLI in a child Python process with socket connection/name-resolution audit events blocked.
- Tests a successful publication through the generated pre-push hook and verifies that the new remote commit is a direct child of the fixture base and changes only the structure output.
- Tests rejection when the snapshot becomes stale during the push hook.
- Tests rejection of invalid pinned market-data inputs, including false/missing `ok`, missing groups, non-UTC closure and duplicate groups.
- Begins a test for publication and unchanged-output behavior, but the excerpt ends before its assertions.

**Important provenance gap confirmed by the visible fixture:**

- The fixture's `market_data.json` is created by `snapshots(NOW)[0]`, whose visible schema contains symbol, interval, status and close time, but no candle-by-candle OHLCV history.
- Separate history fixtures are then generated with synthetic constant OHLCV values for the builder.
- Consequently, the tests visible so far do not establish that the history candles used by the builder are byte-for-byte or value-for-value identical to the candles represented by `market_data.json`. They mainly exercise closure checks and safe Git publication mechanics.
- The publisher's history digest check, as previously reviewed, detects changes to the local history files during calculation; it does not by itself prove those files are the same source content as the published market-data snapshot.
- This is an acceptance gap to resolve in P0 design. It may require an immutable canonical OHLCV snapshot or a source manifest/hash referenced by both outputs, rather than trying to infer OHLCV equality from a summary JSON that does not contain those candles.

**Review status:** Second excerpt partially reviewed; remainder of the test file is still outstanding. No test-suite execution result has been supplied.


### 8.8 P0 publisher test review — final excerpt received (lines 361–515)

On 2026-11-28, the user supplied the final excerpt of `tests/test_market_structure_publish.py`. Together with excerpts 1–180 and 181–360, the full test file (reported as 515 lines) has now been reviewed from pasted source. The tests have **not** yet been executed.

**Coverage visible in the final excerpt:**

- Verifies publication makes exactly one push, creates a direct child of the pinned base, changes only `market_structure_data.json`, and leaves the local HEAD and pre-existing Git index unchanged.
- Verifies unchanged output causes a fetch/revalidation but no new candidate commit or push.
- Verifies remote `main` movement during the builder causes publication to stop.
- Verifies a history input file changing during calculation stops publication before candidate creation.
- Verifies missing history stops before builder execution.
- Verifies remote ref movement/deletion after fetch leads to a rejected push.
- Includes a control test showing that a plain push, without the custom publisher guard, can accept a candidate that is a descendant of a rewound remote ref. This supports the need for the publisher's explicit expected-old-ref check; it is not evidence that the guarded publisher accepts such a rewind.
- Simulates a server-side ref change after the client pre-push hook and expects rejection.
- Verifies server rejection, stale-at-final-check, missing pinned blob and changed working-copy source all prevent publication.

**Overall test-file review conclusion:**

The test file has substantial coverage of the Git publication transaction, source pinning, stale-close rejection, idempotency, history-file mutation during calculation and several ref-race scenarios. This is a useful safety foundation for the current BTC/SOL publication mechanism.

However, these tests do not yet demonstrate the complete agreed P0 architecture:

1. The visible fixtures and publisher constants still assume exactly six BTC/SOL × 1H/4H/Daily groups.
2. No test shown so far proves candle-by-candle OHLCV equality between the history used by the structure builder and the market-data source.
3. No test shown so far proves independent instrument/timeframe failure isolation while healthy lanes continue to publish.
4. No test shown so far demonstrates explicit stale last-known-good retention and prevention of stale data entering fresh-data analyses.
5. No test execution result has been supplied. Source inspection is not equivalent to passing tests.

**Next step:** Do not edit or merge yet. Obtain the actual test-run result from the isolated P0 worktree, then review the full workflow diffs and the complete publisher → builder → market-structure data chain. The P0 implementation should be revised against the agreed independent-lane model before it can be accepted.


### 8.9 P0 publisher regression test run — passed

On 2026-11-28, the user ran the isolated-worktree command:

`python -m unittest discover -s tests -p "test_market_structure_publish.py" -v`

Observed result from the pasted PowerShell output:

- `Ran 23 tests in 39.449s`
- `OK`
- `TEST_EXIT_CODE=0`

All 23 tests in `test_market_structure_publish.py` passed in this local run. The Git initialization hints and deliberate remote-rejection/fatal messages shown during certain tests are fixture/test scenarios; they did not cause the suite to fail.

**Interpretation / boundary:** This establishes that the current 23-test publisher regression suite passes in the user's isolated P0 worktree. It does not establish that the code has been merged/pushed to production `main`, nor does it validate the broader independent-market-data-lane architecture, multi-asset expansion, source candle parity, or live production data freshness. Do not mark P0 architecture accepted solely on this result.

**Next step:** Continue static review of the complete P0 workflow and data path, then design/implement the agreed independent instrument/timeframe lanes and their failure-isolation tests. Keep the isolated worktree and current no-merge/no-production-publish posture until the full review and required tests are complete.


### 8.10 Market-structure engine review — scale-out and fault-isolation gap

Reviewed the user's 2026-11-27/28 PowerShell output for `market_structure.py` (232 lines), alongside the previously shared `build_market_structure.py` and `market_structure_publish.py` implementations.

**Confirmed current scope**
- `market_structure.py` hard-codes `ALLOWED = {"BTCUSDT_PERP.A", "SOLUSDT_PERP.A"}`.
- Its supported intervals are hard-coded to `1hour`, `4hour`, and `daily`.
- It calculates BOS/CHoCH, heuristic candidate order blocks, three-candle FVGs, and equal-high/equal-low chart-liquidity candidates from closed OHLCV candles.
- The code explicitly does not claim that candidate OBs or chart-liquidity levels prove institutional orders or live order-book liquidity.
- The CLI rejects symbols outside the BTC/SOL allow-list.

**Confirmed fault-isolation gap across the shared implementation**
- The previously shared builder expects BTC and SOL across all three intervals (six groups), and raises if any expected group is missing, stale, insufficient, or not READY.
- The publisher's closure validator also requires all six groups to be READY and their closures to match the current interval boundaries.
- Therefore, one failed/stale symbol-timeframe lane can stop publication of the combined market-structure artifact, even when other lanes have valid data. This is not the intended independent-lane architecture.

**Required architectural direction (agreed product goal)**
Keep one canonical, unified ATLAS dataset for consumers, but make collection, validation, calculation, and recovery independent per instrument × venue/source × timeframe lane. A lane failure must not block healthy lanes. Preserve the last known-good lane output and explicitly mark its freshness/status (e.g. READY, STALE, UNAVAILABLE, ERROR); never present retained stale data as fresh. An aggregation/publication stage can assemble the lane outputs into the single canonical dataset. Avoid concurrent workers racing to overwrite the same monolithic file; use lane-scoped artifacts or an equivalent serialized/compare-and-swap aggregation design.

**Expansion boundary**
Do not treat the current BTC/SOL Binance-perpetual implementation as a universal market engine. Equities, FX, commodities, indices, spot, and futures require instrument/venue metadata and source adapters that understand their sessions, calendars, contracts/rolls, timestamp conventions, and volume semantics. The current three timeframes and Coinalyze perpetual symbol format are not a sufficient global abstraction.

**Next review**
Inspect the two workflow files (`.github/workflows/publish-market-structure.yml` and `.github/workflows/test-market-structure.yml`) before approving changes. Then design lane-level failure-isolation tests, including one failed lane while other lanes successfully refresh, stale last-known-good retention, recovery after source restoration, and concurrent publication safety. Keep the current P0 work isolated; do not merge or enable production publishing until the review and tests are complete.


### 8.11 P0 GitHub Actions workflow review — both workflow files received

Reviewed the complete user-pasted contents of:
- `.github/workflows/publish-market-structure.yml`
- `.github/workflows/test-market-structure.yml`

**Publisher workflow findings**
- Triggers on successful completion of `Publish BTC SOL Market Data` on `main`, manual dispatch, and a push changing the publisher workflow file on `main`.
- Uses one concurrency group for structure publication with `cancel-in-progress: false`.
- Checks out `main`, then downloads `1hour`, `4hour`, and `daily` history sequentially from the Cloudflare Worker, then runs `scripts/market_structure_publish.py`.
- Global workflow permission is `contents: write`; consider least-privilege scoping at job level with read-only workflow default and write only for the publishing job.
- A failure in any one sequential history download fails the shell step and therefore blocks the entire structure run. This is consistent with current all-six-groups builder/publisher behavior, but conflicts with the agreed future independent-lane fault-isolation goal.
- The workflow fetches three history responses independently. Matching last-close timestamps does not prove candle-by-candle OHLCV identity between history and the OHLCV source used to publish `market_data.json`. The builder currently checks group readiness, candle count and closure alignment, not full OHLCV parity.
- The one combined `market_structure_data.json` output and six-group all-or-nothing validator mean one bad lane can prevent healthy lanes from updating.
- The workflow has no explicit artifact/source-manifest handoff tying the structure calculation to the exact immutable OHLCV package used by the market-data publisher.
- Its name and endpoint/symbol scope remain BTC/SOL-specific; this is not yet the multi-asset/multi-market engine architecture.

**Test workflow findings**
- Runs the full `tests/test_*.py` unittest discovery on configured pushes, pull requests targeting `main`, and manual dispatch.
- Uses Python 3.12, `actions/checkout@v5`, `actions/setup-python@v6`, and workflow-level `contents: read`.
- Pull requests targeting `main` are tested without granting write permissions.
- The push path filters include the engine, builder, publisher, both relevant test files, and the workflows themselves.
- Consider adding a timeout and a concurrency policy for redundant CI runs; these are maintainability improvements, not the central P0 correctness gap.
- Manual dispatch is not explicitly restricted to `main`; the job is read-only, so this is not a production-write exposure, but branch/ref behavior should be intentional and tested.
- The workflow's BTC/SOL naming reflects the current limited scope.

**Review conclusion**
The current workflows are internally consistent with a single combined BTC/SOL structure publication, and the 23 publisher tests passed in the user's isolated worktree. However, they do not implement independent instrument/timeframe collection, validation, recovery, or publishing. A single failed history request currently blocks the complete Structure job. Same-close validation is weaker than exact OHLCV input identity.

**Required P0 architecture before acceptance**
1. Produce or identify one immutable, validated OHLCV source package/manifest per instrument × venue/source × timeframe lane. Include source identity, interval, close timestamp, candle count/range, and deterministic content hash.
2. Ensure downstream analysis consumes that exact package or verifies exact candle-by-candle OHLCV equality—not just matching close timestamps.
3. Validate lane completeness and continuity (missing/duplicate/misaligned candles, invalid OHLCV, stale closes) independently.
4. Permit healthy lanes to refresh when another lane fails. Retain last-known-good output for a failed lane with explicit freshness/status metadata; never label stale retained data as fresh.
5. Aggregate lane outputs into one canonical dataset using serialized or compare-and-swap publication so concurrent lane updates cannot overwrite one another.
6. Add tests for partial provider failure, exact OHLCV mismatch with identical close time, missing candles, stale lane retention, successful lane recovery, and concurrent aggregate writes.
7. Keep write permissions least-privilege: read-only workflow default and write only in the minimal publication job.

**Current status:** Static workflow review complete. No repository application code, production workflow, or main branch was changed by this review. P0 remains isolated and not approved for merge/production deployment.


### 8.12 AI Duo operating model — use the integrated agents for engineering tasks

The user correctly reminded us that ATLAS AI Duo Control Center was built specifically to coordinate the real Codex CLI and Claude Code CLI in the same project environment.

The 2026-11-24 handover record confirms:
- Current panel path: `C:\Users\HOME\atlas-ai-duo-control\atlas-ai-duo`.
- Launch script: `ATLAS_Panel_Ac.bat`.
- The panel manages real Codex CLI + Claude Code CLI workflows in an approved, isolated worktree arrangement.
- The P0 repository worktree is separate from the actual `main` clone.
- At the time of that handover, no new task had been started and the panel's last observed state was idle / 0%; real live Codex↔Claude progress-state transitions had not yet been independently validated.

**Operating correction:** For future ATLAS engineering tasks, use the integrated AI Duo as the primary execution/review environment rather than routinely asking the user to manually inspect and paste large source files. Assign one agent a bounded implementation or architecture task and the other an independent review/challenge task, with explicit scope, acceptance tests, and stop conditions. Keep all work in the isolated P0 worktree or a fresh task-specific worktree. Do not allow either agent to write to production `main`, push, open PRs, merge, rebase, or trigger production workflows without the user's separate explicit approval.

The ChatGPT conversation remains the coordinator: clarify architecture, prepare task briefs, assess evidence/results, challenge unsupported conclusions, and record decisions. It should not imply that the two CLI agents are automatically running merely because the panel is installed; a task must be explicitly launched/approved in the panel.

**Immediate next action:** Route the P0.2 independent-lane architecture design through AI Duo. First request a read-only design/review (no file modifications), with Codex and Claude independently assessing lane identity, immutable OHLCV package/manifest, exact candle parity, per-lane failure recovery, stale last-known-good retention, and safe aggregation. Reconcile disagreements before authorizing any implementation.


### 8.13 AI Duo P0.2 revised design review — 2026-11-28

**Status: conditional design direction accepted for further review; implementation and deployment NOT approved.** User supplied Codex's revised report following Claude's critique. Codex reports source inspection but could not verify the P0 Git worktree completely due to ownership/worktree errors, or access the roadmap URL. Claude explicitly lacked source access; its critique is a plan review, not an independent source-code audit. Neither agent changed files or Git settings, ran tests, or published according to the supplied report.

Recommended scope: local offline shadow pilot of six BTC/SOL × 1H/4H/Daily lanes. Preserve existing P0 worktree and live legacy writers/consumers. Shared batch acquisition first, bounded retry for transient failures, publish valid canonical lanes independently, then bounded per-lane recovery and a separate guarded publication if recovery succeeds. On ref conflict, use a newly verified base and recompute, not blind rebase. Actual per-lane recovery through existing Worker is not demonstrated; its reported all-or-nothing interval response requires an approved allowlisted single-lane interface or equivalent source adapter later. No live Worker changes or remote shadow ref creation authorized.

Positive design points: immutable normalized OHLCV snapshots, versioned instrument/market/timeframe registry, deterministic serialization and Git-blob verification, one manifest for pilot, read-time freshness from a pinned commit, last-good retention, monotonic close, explicit retry budgets and provider cooldown, controlled path-scoped publication, fixed as_of, legacy shadow parity and workflow/consumer inventory before any cutover.

Coordinator's remaining acceptance conditions:
- Resolve worktree identity, ownership and access in the correct local environment; verify current four-file backup and any additional uncommitted/untracked changes before touching them. Do not bypass ownership globally. Claude must independently inspect the actual sources or be clearly reported as unavailable for source audit.
- Separate deterministic normalized candle-content digest from collection/provenance metadata (retrieval times, etc.). Compare same-close candle content, not timestamps or changing metadata alone; specify historical correction detection/quarantine. Verify Market Data indicator calculations and Market Structure use the same canonical candles and preserve legacy numerical/schema semantics. SHA256 alone is not proof of upstream exchange authenticity.
- Separate last-good freshness, latest attempt outcome, and signal eligibility. Derive freshness at read/decision time using the expected close and session rules; never advance original data timestamps or legacy checkedAtUTC merely because a refresh failed. Specify behavior for an invalid new candidate while an existing snapshot is still current.
- A content-addressed snapshot reused in two commits may legitimately have the same digest. Test that readers pin one manifest commit and reject unreferenced or mismatched content, not that all objects originating in another commit must fail hash checks.
- A shadow fixture is not a live isolation guarantee. Test missing/duplicate/misaligned bars, changed OHLCV at same close, stale decisions during publisher outage, one-lane and whole-interval failures, retry bounds and cooldown persistence, dropped runs, ambiguous push responses and concurrent updates. No live API calls in the initial implementation/testing stage.
- Keep the master P0–P4 roadmap numbering unchanged; Codex's alternate P1–P4 mapping is a proposal only because it could not read the roadmap. Supply the roadmap text to both agents before their next review. Legacy writer cutover, market calendars, remote shadow storage and broader expansion require separate acceptance.
- Earlier handover dated 2026-11-24 reports Windows and Ubuntu 28/28 combined publisher/structure tests, Ubuntu 96/96 full suite, 5/5 repeat rounds and a 4/4 SHA-verified backup; the later 23/23 Windows result is a fresh publisher-only run, not evidence those earlier checks did not occur. Earlier results are historical reports, not a verification of today's files.

**Immediate next action:** diagnose local worktree identity/access with minimal read-only commands from user's Windows session, then verify backup and arrange genuine dual-source review. Do not authorize coding, commit, push, PR, rebase, production actions, Worker deployment, strategy or paper changes. Documentation updates only on existing docs branch.


### 8.14 Local P0 worktree access checkpoint — 2026-11-28

User's Windows PowerShell successfully ran `git --no-optional-locks -C "$p0Repo" rev-parse --show-toplevel` and `git --no-optional-locks -C "$p0Repo" status --short --branch`. The intended P0 worktree and branch `ai/duo-20261123-211942-71d632` were recognized. The expected two modified workflows and two added (previously reported intent-to-add) publisher/test paths remain present. Three untracked entries are visible: Python cache directories under scripts and tests, plus an unusually named entry of unknown origin. No content of the unexpected entry has been inspected; do not delete, stage, or execute it. The Windows result demonstrates local Git access under the user's session only; it does not resolve or prove the cause of the AI Duo agent's ownership/worktree errors.

Next: verify the existing P0 backup against current four-file bytes, inventory the unexpected untracked entry using metadata only, and distinguish the agent's actual execution environment and authorized read scope from the user's Windows session. Keep original worktree and backup untouched. No global safe.directory change, commit, push, PR, merge, rebase, code modification or live workflow invocation. Independent Claude source review remains outstanding.


### 8.15 P0 backup integrity reverified — 2026-11-28

User's Windows PowerShell confirmed that the existing 2026-11-24 P0 ZIP backup exists (11,004 bytes). A read-only ZIP-entry SHA-256 comparison, without extraction, returned MATCH for all four intended P0 source paths: both market-structure workflows, scripts/market_structure_publish.py, and tests/test_market_structure_publish.py. Thus the four current source files match the backup byte-for-byte as reported by the user's terminal. This also links the current four-file state to the earlier backed-up P0 version, but is not a fresh execution of the entire test suite. The backup does not establish coverage of the unexpected untracked entry or cache directories; leave these untouched and excluded from any future task inputs unless explicitly reviewed. No restore, application-code change, Git configuration change, or production action was performed. Next gate: diagnose AI Duo agent execution identity, working directory, Git metadata access, and Claude source-read permissions using a bounded read-only panel task. Do not globally relax Git ownership checks or sandbox controls. No P0.2 coding approval yet.


### 8.16 AI Duo access diagnosis — revised joint report, 2026-11-28

User provided the revised Codex/Claude access-diagnosis report. It is a review of prior observations, not a new execution. Codex reported successful PowerShell directory change and full reads of four candidate P0 source paths, but no independent comparison against the official four-path ZIP-derived hash reference. Git reported dubious ownership (HOME session vs BUILTIN\\Administrators owner); a separate git -C Permission denied remains unexplained. User's own PowerShell previously recognized the target worktree/branch and matched all four source files to the ZIP (4/4). These are different execution contexts; neither result invalidates the other. Claude reported no shell or filesystem tools; its source/metadata access remains unverified. No claim about the orchestrator being elevated or its actual permission configuration is established.

Coordinator decision: stop repeating diagnosis prompts until the local panel's actual Claude CLI invocation and tool/permission configuration have been inspected. Preserve existing P0, backup, and untracked entries; no global or temporary safe.directory exception, takeown, icacls, sandbox bypass, hidden-file reads, or production changes. First identify relevant panel launcher/source locations using read-only inspection; then assess a narrowly scoped read-only source-review mode with actual Claude tools and a separate per-agent access proof. The final verification reference must use the official four relative paths, independent SHA256 values from the existing ZIP, and current verified HEAD. Git metadata access and file reading are separate checks. No coding/cutover approval yet. No panel change has been made.


### 8.17 Claude source-access root cause confirmed — 2026-11-28

The user's local PowerShell source excerpts show that panel `atlas_duo.py` function `ask_claude` explicitly invokes Claude with `--tools ""`, `--disallowedTools "mcp__*"` and `--permission-mode plan`. Its comment states that Claude has no built-in or MCP tools and sees only supplied text. `code_review_prompt` explicitly tells Claude that it receives a diff and cannot run tools. This confirms the intended text-only launch configuration, not a mysterious filesystem permission failure. The supplied `test_claude_stdin_review.py` protects long prompts via stdin (Windows command line length) and resumed review context; the shown test checks presence of --tools, not the complete permission policy. Codex is separately launched with read-only or workspace-write sandbox mode and Windows MXC configuration; its Git metadata permission issue remains unresolved.

Proposed, not yet approved: retain existing text-only review unchanged as the default and introduce a separately authorized source-review capability. Prefer a bounded, allowlisted source evidence packet assembled by the orchestrator directly from verified local bytes (not Codex's summary), with file paths, SHA256, base identity, explicit omissions, roadmap and relevant source/diff, delivered through stdin. This supports independent reasoning over the same evidence without enabling shell, write or MCP tools; it is not independent filesystem-access verification. If direct Claude tool-based source reads are required, design and test a distinct narrowly scoped review mode on an isolated read-only source copy; do not assume plan mode or a directory flag enforces OS-level read-only isolation. Inspect actual launch call sites, context limits, normal/resume flow and tests before choosing implementation. No panel edits, permission relaxation, P0 code changes or production actions performed. Documentation only on this branch.


### 8.18 Deep Source Review design — Codex initial plan, 2026-11-28

User selected Deep Source Review development. Codex completed a read-only panel-source design session. Proposed: server-defined allowlists, content-addressed shared evidence, independent initial reports, two cross-reviews, explicit scoped consent, typed approval state, source citations, security and regression tests. No implementation or tests reported. Preserve existing text-only mode and P0.

Coordinator review: commit-only evidence is inadequate for the verified four-file uncommitted P0 overlay; define separate committed and explicitly authorized frozen worktree/backup source profiles with provenance, and keep unknown untracked entries excluded. The roadmap lives on the separate docs branch, so pin its commit independently from the application base. Read-only Codex sandbox is not proof of packet-only access; verify actual isolation before making that claim or fail closed. Proposed evidence size limits require validation against real source sizes; no silent truncation. Prefer a small offline first implementation in a separate panel copy, with existing mode regression and security tests; richer UI/resume can follow. Claude's next task is a text-only independent plan critique, not a direct source audit. Implementation not authorized yet. No production or panel changes.


### 8.19 Deep Source Review V1 — Claude critique and coordinator scope recommendation (2026-11-28)

The supplied Claude report was a text-only critique of Codex's plan and coordinator notes, not an independent audit of actual panel or P0 sources. Accept the design direction: separate committed snapshot and verified overlay profiles; independently pin the Roadmap source; distinguish content integrity, provenance, authorization and model isolation; require two independent initial reports and validated cross-reviews; deterministic synthesis; typed approval gates, no model-text control or publish path; explicit byte limits and omissions; fail closed on invalid inputs or incomplete reports. No automatic retry or resume in V1. Defer richer history, section picker and recovery to a later release.

Coordinator recommendation for the first isolated prototype (not yet implementation approval): use synthetic fixtures and an independently verified ZIP overlay as the initial uncommitted source option; consider live worktree overlay later after safe path/handle and identity checks. No unknown untracked content, automatic fetch, provider calls in fixture tests, or edits to the running panel or Quant Engine. Treat extra tracked changes as a blocker for live-overlay identity claims; exclude and disclose unrelated untracked entries rather than reading them. Use a separately pinned local Roadmap export or verified local blob, never silently substitute main. Mock both model adapters initially; do not enable live Deep Review if packet-only model isolation is unverified. No blanket permissions changes.

**New security observation:** The user-supplied terminal output included literal tool-like Write and ExitPlanMode markup, despite the known Claude launcher configuration disabling built-in tools and MCP. The printed desktop report path confirms the wrapper reported its output; the markup alone does not establish a real Claude file write or mode transition. Check only metadata of the exact named plan-file path, without reading its content, deleting anything, or relaxing permissions. Independently verify actual CLI isolation with synthetic canaries and structured result validation before live use; arbitrary output must never be executed or interpreted as authorization. Existing panel and P0 remain unchanged by this coordinator review; the underlying provider-side behavior is not yet established. Documentation update only. 


### 8.20 Deep Source Review V1 — isolated implementation authorization (2026-11-28)

User explicitly approved isolated V1 development after the Codex plan, Claude text-only critique, and coordinator review. The reported exact Claude plan-file path was not found during the user's metadata-only check; this does not prove general tool isolation. Scope authorized: a separate local prototype of the evidence-packet and review state-machine core using synthetic source fixtures and mock model adapters, with offline tests. The initial prototype is intentionally standalone; no changes to the running panel, existing P0 worktree, backup, production workflows, research/paper systems, Git permissions, or main. No commits, pushes, PRs, rebase, real model-adapter activation, or production deployment. Begin with immutable evidence/provenance, distinct source and roadmap pins, deterministic hashes, strict allowlists and ZIP overlay validation, bounded context with explicit omissions, authenticated/one-use approval contract, independent reviews, cross-review validation and deterministic synthesis; fail closed on unverified isolation or incomplete results. Existing panel integration and any real source/provider review remain subsequent acceptance gates. The user must launch local Codex; implementation and tests have not yet been observed. Documentation update on this branch only.


### 8.21 First Deep Source Review implementation attempt — rejected at acceptance gate (2026-11-28)

User supplied the local Codex execution log (1,012 lines). Codex reported building a copy/integration based on the neighboring existing panel, contrary to the authorized standalone, synthetic-only prototype scope. The shown patch introduces a committed-HEAD text bundle, file-extension/name filtering, one source-sharing approval, two initial model calls and a third Codex synthesis call, plus UI/CLI changes. It does not implement the required packet SHA-256, strict positive per-path allowlist, verified ZIP overlay, independent Roadmap pin, structured cross-reviews, hash/nonce-bound final approval, or fail-closed model isolation. Its real-adapter code path is not authorized for execution. A real checkout Git access attempt was denied; the log also shows process-local GIT_CONFIG_COUNT/KEY/VALUE safe.directory wildcard settings for a temporary test subtree, contrary to the no Git trust exceptions restriction. No persistent Git config change is established. No evidence in the supplied log establishes modification of the existing live panel or main; do not claim independent verification of their local bytes.

Reported full-suite runs: 43 tests, 9 errors, 1 skipped; then 44 tests, 9 errors, 1 skipped (34 passed). A subsequent focused repo-identity test run reported 3/3 passed after mocking one preflight call and using the temporary trust exception; no final full-suite pass. Codex attributed nine HTTP errors to sandbox loopback restrictions; that causal explanation is not independently verified. Actual model invocations by the proposed feature were not exercised.

Decision: REJECT this candidate for integration or live use; retain its files unchanged as evidence. Do not launch its panel or real-adapter mode. Retry only the already approved standalone mock-only core in a new empty folder, no existing panel or repository access and no Git commands/trust overrides; synthetic committed byte records are sufficient for the initial fixture-level contract, and real Git collection remains a later acceptance gate. Require deterministic packet hashes, exact allowlist and ZIP-derived expected hashes, distinct source/roadmap identities, bounded validation, independent mock reviews and structured cross-reviews, deterministic disagreement-preserving synthesis, one-use hash-bound approvals and fail-closed behavior. All fixture files and tests local to that folder; no real model calls by prototype, no network, no deployment. Preserve P0 and production. Documentation-only update on this branch.


### 8.22 Clean standalone Deep Source Review V1 prototype — preliminary test success (2026-11-28)

A second attempt initially received only the first prompt line when the multiline PowerShell argument was passed to the CLI; the subsequent stdin invocation visibly delivered the complete approved scope. The user-supplied completion log reports creation of only deep_review.py, test_deep_review.py and README.md in a separate prototype directory. Two reported offline test runs passed 21/21, with zero failures/errors/skips. Reported features include deterministic content hashes, exact namespace allowlists, expected-hash ZIP overlays, bounded validation, fixed mock responses, mutual structured cross-review, deterministic disagreement-preserving synthesis and single-use final report approval (including a concurrent release test). This is preliminary fixture-level evidence, not independent source or host verification. No actual model-adapter isolation or real Git provenance is demonstrated. The README describes content IDs rather than independently pinned Git commits, a final approval rather than a demonstrated pre-disclosure gate, and caller-asserted identity/in-memory tokens; provenance retention for base versus overlay also needs verification. Static mock replay is not live independent review. Next: text-only Claude code audit of exactly the three synthetic prototype files, with raw-byte hashes and bounded stdin; independently review findings, add missing tests and retain the live panel and real P0 untouched. No integration, real source collection or live Deep Review activation authorized. Documentation-only update.


### 8.23 Clean prototype Claude source critique — hardening required (2026-11-28)

The user supplied Claude's text-only review of the three synthetic prototype sources. Claude stated it read supplied code, did not run tests or independently verify supplied hashes, and rejected security acceptance (2 high, 5 medium, 5 low, 1 informational findings). It recognized canonical hashing, ZIP safeguards, cross-review binding and atomic one-token consumption, but identified caller-asserted human approval, missing pre-disclosure control, unbounded/reissuable approval tokens, missing overlay provenance and trusted policy anchor, mutable-input snapshot races, limited secret patterns, validated-result return race, case aliases, ZIP/JSON/limit edge cases, missing mock label and regression tests.

Coordinator decision: retain the 21/21 clean baseline; harden only a separate copy of its three files under the already approved isolated mock-only scope. Distinguish source-disclosure approval (must precede any mock adapter invocation) from authorized operator report preview (required before final acceptance) and downstream approved report release. Simulate a separate trusted operator capability/channel, one-use session/stage/hash-bound decisions, rejection, expiry and bounded storage; do not claim Python object privacy or same-process HMAC proves real human identity or OS isolation. Revalidate against separately frozen trusted synthetic policy and expected provenance rather than packet-derived allowlists; keep content identity separate from provenance identity, bind both to approvals. Do not rerun reviewers at release; validate frozen artifacts and return the exact approved bytes. Preserve existing valid coverage and add regression tests for all material findings. Record before/after raw file hashes. Real Git/Roadmap pin verification, live adapters and panel integration remain separate gates, not authorized by this hardening task. No changes to live panel, P0 or main. Documentation-only update on this branch.


### 8.24 Hardened standalone prototype — 30/30 reported tests (2026-11-28)

The user supplied the hardening execution log. Codex reports retaining the 21-test coverage and adding nine regression tests; final offline run 30/30, zero failures/errors/skips, exit 0, README synthetic example executed. Reported changes include two-stage approval, simulated operator capability, one pending approval per session, expiry and atomic consumption, independent expected packet/provenance pins, ZIP raw digest and manifest/file origins, detached input snapshots, stricter ZIP/JSON/path checks, MOCK-ONLY report label and delivery of stored approved bytes without reviewer rerun. Raw SHA-256 reported: deep_review.py 72520ce68da959ccbefe983f62b60122f1b3660ff35ff6de4f93916f0fe750b3; test_deep_review.py be1a5b2c8101f03f02625bd74e09f85c1fd67b77145ef4b9a8cdc6be94ab6a6d; README.md 22cca7e1f37c808f5993bd301aa942374e17f056a75b14cfab8e548e6e3894ce. These are user-supplied execution evidence, not independently verified host bytes. Next: verify those hashes before a second bounded text-only Claude audit of the exact three files. Check terminal rejection/stop semantics, strict trusted policy provisioning, fail-closed ZIP/resource bounds, test coverage and capability boundaries. Do not mistake same-process mock authority for actual human authentication or real adapter isolation. Live Git provenance, durable audit records, actual adapter isolation and panel integration remain unapproved subsequent gates. Preserve both prototype baselines and live systems; documentation only on this branch.


### 8.25 Hardened prototype second Claude audit — targeted closure required (2026-11-28)

User-supplied local audit preparation reported SHA256 MATCH for all three files against section 8.24. Two separate text-only Claude calls were used due to the context cap: one received implementation, the other tests/README. Both withheld acceptance; the missing implementation/test evidence objections (including the second report's critical label) reflect this split, not a demonstrated critical code defect. Claude did not independently hash or execute the files. Coordinator accepts the substantive issues: missing terminal authenticated reject/stop and revocation, missing session/result lifetime, unbound reviewer recipients, possible quadratic secret regex CPU cost (requires measurement), and stop-versus-in-flight completion race. Preserve operator preview, distinguish malformed input from explicit rejection, prevent terminal-state resurrection, bind independently pinned mock recipient identities and review context, and maintain bounded resources. Existing exact mock type and TTL validation already visible in the prior patch; add negative coverage rather than assume they are absent. Add independent golden vectors, stage/hash mismatch and expiry/concurrency tests, ZIP and parser edge cases and offline side-effect guards. Keep original 30-test candidate immutable and work on a separately hash-verified copy only. For the next audit use a single coherent evidence packet including full implementation, tests, README and execution output if within a verified bound, or explicit complementary review scopes plus a cross-document reconciliation; never count missing context as a source defect. No real adapters, Git collection, live panel integration or P0 changes authorized. Documentation only on this branch.


### 8.26 Standalone Deep Source Review V1 RC — 49/49 reported tests (2026-11-28)

The supplied Codex execution log reports Python 3.13.17, complete discovery run 49/49 passed in 0.559 s, no failures/errors/skips, 19 additional tests and a successful README example under Python-level offline test guards. Changes address explicit terminal decline/stop/revocation, prevention of stopped/expired result resurrection, absolute session/report deadlines, reviewer/context pins, independent golden hash vectors, concurrent state transitions and additional parser/resource/provenance tests. Five synthetic scanner benchmark families at 32/64/128 kB passed the stated median performance and scaling checks; worst reported 128 kB median 11.433 ms (JWT repeated starts). This is measured fixture evidence, not a universal complexity or hard timeout guarantee. Raw SHA256 reported: deep_review.py 05ef527002355727992bd8870909a778125cb5d6f801d2b977d178cffbfdaf97; test_deep_review.py d5dc2d9740d97a3479e5a37fa41ca5edd9c25d73b002fa8f461eedfcd2bef215; README.md 50a48ead55e67168772865680132e0c53ea214e0c7a1689a201dd0f76e5f2bac. README example report SHA256 7f7f3a283b5414a8501bfba9fc45a7024a0e58724d5cfd7905ea9efa44684056.

Status: RC pending independent mock-only acceptance. Freeze candidate, verify all three raw hashes, rerun local offline tests and send full implementation, tests, README and test execution output together to Claude in one bounded text-only audit. If a coherent packet cannot fit, fail explicitly; do not repeat the previous incomplete-scope audit. Assess remaining concrete acceptance blockers only, distinguish mock trust assumptions and future live integration gates. Python guards do not prove OS isolation, operator capability is simulated, context hash is a caller-provided identity, stop prevents result retention but cannot retract previewed/delivered data or forcibly terminate in-flight work. Actual Git provenance, real reviewer isolation, authenticated IPC, durable audit and panel integration remain separate unapproved gates. No live modifications. Documentation-only update on this branch.


### 8.27 Deep Source Review V1 RC — independent MOCK-ONLY acceptance (2026-11-28)

The user supplied the final local verification and Claude audit transcript. All three RC raw-file hashes from 8.26 matched before and after a fresh complete unittest discovery run; 49/49 passed in 0.550 s, exit 0. The coherent text-only audit packet was 105,387 bytes and included implementation, tests, README and fresh test output. Claude reported statically reviewing the supplied material without tools or file changes; it did not independently recompute hashes or execute tests. Explicit verdict: ACCEPT for standalone offline MOCK-ONLY prototype, zero identified acceptance blockers. Prior terminal reject/stop/revoke, expiry, reviewer/context binding, state resurrection, scanner performance, golden vectors and concurrency findings judged closed within scope.

Coordinator decision: accept and freeze the exact 8.26 RC as the mock-core baseline; no further prototype feature expansion. This is a logical baseline designation, not a claim that local files were made immutable or a release was published. Retain reported raw hashes and final audit transcript as acceptance evidence. Nonblocking observations: expiry may mask original exception, heuristic secret-scanner false positives, small additional test cases, host-dependent timing, independent origin of golden vectors not independently demonstrated. Real integration remains gated: independent actual Git source/Roadmap pin provisioning and ZIP backup provenance, packet-only real reviewer isolation, separate authenticated operator channel/IPC and protected bearer tokens, real response provenance, cancellation/timeouts, durable audit and isolated panel regression tests. Python mock guards are not OS isolation and mock acceptance is not live security approval. Request explicit human approval for the next isolated integration design stage before implementation. Do not access real P0 or change the live panel/main/research/alerts; no deployment. Documentation-only update on this branch.


### 8.28 Phase 2 — isolated integration design authorized (2026-11-28)

Human approved starting the isolated integration design after mock-core acceptance in 8.27. This authorizes design/read-only planning, not real-source disclosure, production changes, installation, live adapter activation or implementation. Freeze the accepted three-file RC baseline and preserve existing analysis/development modes. Design sequence: (1) define a packet-only reviewer boundary and demonstrable positive/negative isolation tests using synthetic data; (2) separately pin source and Roadmap commits and verify backup overlays with independent expected hashes; (3) map explicit human approvals to authenticated local control, session/stage/recipient/context/evidence hashes, cancellation and durable audit; (4) design a third panel mode on an isolated copy and regression gates; (5) obtain explicit approval for each implementation and later live use. No automatic retries/resume in V1. Mock acceptance does not establish OS isolation or actual provider guarantees. Require independently reviewed concrete design and fail closed where isolation cannot be established. Do not disclose real P0, credentials or arbitrary repository data to models; do not modify live panel, main, research, alerts or workflow state. Documentation-only update.


### 8.29 Phase 2 design and independent critique — architecture decision pending (2026-11-28)

User supplied the successful design-only Codex/Claude CLI transcript after correcting the Claude executable discovery (.exe rather than .cmd). Codex proposed a signed packet, independently pinned source/Roadmap, separate API gateway and workers, four-report flow, local approval and durable audit. Claude returned conditional rejection with 11 critical, nine high and three medium design findings, not demonstrated defects in the accepted mock core. Main unresolved topics: same-user adversary trust boundary, stateless API versus agent CLI, provider evidence limitations, supervisor-verified local isolation, secret scanning, safe Git object reads, ZIP trust root, authenticated human approval/IPC, cross-provider disclosure, audit integrity and default-deny gate matrix. Claude output included literal Write/ExitPlanMode markup; it is not proof that tools ran or that the named file exists. Neither design report proves OS/provider isolation.

Coordinator recommendation: avoid turning Duo into an open-ended enterprise security project. Retain the accepted mock baseline and existing CLI analysis/development modes, defer real Deep Source Review activation until a bounded, explicitly approved architecture and demonstrable isolation are available. Decide whether to prioritize Engine P0 using the established workflow or commission a separate API-based integration design; new API credentials, costs, service accounts, installation and real source disclosure are not authorized by prior design approval. No changes to live panel, Engine, research, alerts or main. Documentation only on this branch.


### 8.30 Priority decision — return to Engine P0 (2026-11-28)

Human directed that real Deep Source Review integration be deferred and ATLAS Quant Engine development resume. Preserve the accepted 49-test standalone mock RC and both Phase 2 design reports; no new Duo implementation or API/service-account installation. Resume P0 data integrity from the existing isolated four-file publisher candidate and verified backup evidence. Previous Windows 23/23 result is historical evidence, not fresh acceptance. Revalidate current main, workflow status, candidate/base divergence and exact backup hashes before any implementation or deployment decision. Preserve existing research, paper, alerts, data collection and live workflow contracts. Existing CLI analysis/development modes may be used under their previously approved boundaries; no real Deep Source Review activation. This priority decision does not authorize commit/push/PR/merge, live changes or workflow triggers. Documentation-only update.


### 8.31 Engine P0 checkpoint — fresh candidate verification (2026-11-28)

Remote main pinned at 9c6d5884a822e1ae2eb12cd3e0f005077e4a6a0e for comparison with candidate base 2b641d007324a48bb39b9addb83f38f562594cfb: 240 commits ahead, comparison lists only market_data.json and market_structure_data.json changes. Existing publisher/test workflow, builder and market_structure.py blob IDs match across the two refs; new candidate Python files are not in the old committed base. User terminal confirms unchanged P0 HEAD and the same four candidate changes (two modified workflows, two added Python files). Fresh publisher-only Windows unittest run: 23/23 OK in 39.269 s. All four raw SHA256 hashes match the existing backup before and after tests:
- .github/workflows/publish-market-structure.yml: bf9c3250af0c180273fc7f189b14b5ff60834a0d12ed6b1e4b51f8c4f78b34a7
- .github/workflows/test-market-structure.yml: ec219c85b531229c5ab71d1998300bfd8f69029d28050bdffb3b6351fd6566e4
- scripts/market_structure_publish.py: 801d94720168312241d80780d454d5f1daca6beab6d30f2db0c8eb10b2736273
- tests/test_market_structure_publish.py: f408bc61c0979a04550f09c252bc30d0d1a282ee0f7f117dc16cb7c4517abc9d

Local temporary fixture Git pushes/rejections are expected test activity, not evidence of live deployment. Untracked cache directories and unexpected untracked entry remain excluded; no cleanup authorized. LF/CRLF warnings noted; retain raw bytes and distinguish Git blob normalization from raw-file hashes. Checkpoint passed, but not final deployment acceptance: obtain existing four-file ZIP for source review without extracting into live tree, verify pinned hashes, review history-download-before-pin and exact OHLCV parity gaps, assess full suite and CI Python compatibility on an isolated current-base candidate before explicit implementation/publish decisions. Live workflow health not yet independently verified. No code changes or workflow triggers; documentation-only update.


### 8.32 P0 candidate source audit — data integrity closure required (2026-11-28)

User uploaded the existing four-file ZIP plus SHA256.txt. Independently computed raw SHA-256 values of all four archive entries matched 8.31 and the included manifest. Read-only inspection confirms publisher pin/worktree checks, history digest before/after calculation, six READY UTC close checks, single output-only direct-child commit, final fetch/ref pin, generated pre-push hook and one normal push. Tests use temporary local repositories and include a fixture-only Git configuration. No live publishing executed.

Remaining concrete gaps: workflow downloads three history files before publisher pins/checks HEAD and remote main; builder compares closing timestamps but not last-candle OHLCV (market_data.json exposes candle.open/high/low/close/volume), and neither shared full-history identity nor contiguous candle spacing is established. A locally executed synthetic check of only the closure functions accepted intentionally mismatching candle values with identical UTC closes. At pinned main 9c6d5884a822e1ae2eb12cd3e0f005077e4a6a0e both published JSONs have six READY groups and matching closes (19:00Z hourly, 16:00Z four-hour, 00:00Z daily); hourly history lengths differ (335 market versus 300 structure), not itself proof of incorrect candles. Full OHLCV parity and workflow health remain unverified.

Recommended next bounded P0 implementation: preserve original candidate and ZIP; in isolated new workspace design/fix pre-download pin and remote consistency, exact normalized last closed OHLCV equality with explicit numeric contract, strict contiguous closed-history validation for BTC/SOL, deterministic regression fixtures; update candidate test fixtures that currently omit candle OHLCV. Full shared canonical history identity and lane recovery remain P0.2 shadow scope. Revalidate all existing test contracts and Windows/Linux/Python 3.12 compatibility before deployment review. No implementation, live change, workflow trigger or publishing authorized by this audit. Documentation-only update.


### 8.33 P0 Data Integrity — isolated implementation authorized (2026-11-28)

Human approved bounded implementation of the three remaining P0 gaps in 8.32: pre-download HEAD/remote pin, normalized exact last-closed OHLCV comparison, and strict contiguous BTC/SOL closed-history validation. Preserve the four-file backup and original worktree; work only in a new isolated candidate directory with pinned, explicitly selected source bytes. Existing CLI development/review modes only; no real Deep Source Review activation. Use synthetic fixtures and temporary local Git repositories for tests, no production network/publish or workflow triggers. Preserve existing publisher race protections and consumer schemas; distinguish latest candle equality from full canonical history identity (P0.2). Require no silent numeric tolerance, no forward fill or interpolation, and fail closed on missing or malformed data. Check existing and new tests, raw hashes and independent review before any deployment decision. No commit/push/PR/merge to real repository, no live panel changes, no new credentials or Git trust overrides authorized. Documentation-only update.


### 8.34 P0 Data Integrity first candidate — revision required (2026-11-28)

Codex implemented changes to six files in an isolated candidate; test workflow unchanged from the original backup. Final full discovery 40 tests, 15 errors at temporary fixture initial Git push (Git for Windows sh.exe NtCreateDirectoryObject access denied 0xC0000022); focused 25/25 passed in 0.775s. Python 3.12 grammar check passed for five Python files, not runtime compatibility. No production action reported. Concrete blocker: builder and tests incorrectly place OHLCV directly on market row; pinned production market_data.json has nested candle.open/high/low/close/volume. Reject this candidate for release. Restore bounded download retry behavior removed by replacing curl with urlopen, without undoing pre-download pin. Require production-shaped synthetic fixtures, reject flat-only rows, missing/invalid candle object and conflicting duplicate JSON keys, preserve exact numeric parity, no schema change. Preserve original candidate and backup; revise a new isolated copy. Run full offline tests outside the Codex sandbox under the user's existing Windows execution context with file-only Git transport, not relaxed trust settings; Linux/Python 3.12 and independent Claude source review remain required. Full common history identity stays P0.2. No live code/workflow changes. Documentation only.


### 8.35 P0 Data Integrity R2 — Windows offline regression checkpoint (2026-11-28)

R2 corrects nested candle OHLCV schema, duplicate JSON keys, and bounded transient HTTP retries. Codex sandbox run: 32/47 passed, 15 Git fixture setup errors (sh.exe NtCreateDirectoryObject 0xC0000022); independent normal Windows PowerShell full discovery: 47/47 OK in 58.502s, exit 0, including all 15 Git integration tests. No production deployment reported. Final seven raw SHA256 pins:
- .github/workflows/publish-market-structure.yml: 4d22b7554cebe7cc90e3adc7dbc687e64bafec467642f225427b6de6738eddc3
- .github/workflows/test-market-structure.yml: ec219c85b531229c5ab71d1998300bfd8f69029d28050bdffb3b6351fd6566e4
- build_market_structure.py: e531c68261f547b892d5c0e0743eaed57333de8e2cfa6a7da093e424d83742a6
- market_structure.py: f601b9879baa5b1ab325f8db4f33b6cadd6c05376a706bdb5b4e944d86ad9bf1
- scripts/market_structure_publish.py: d9f031c5c5804bb61f522c826ae10773f50e24f5d2634db0dd9761e19362d2ec
- tests/test_market_structure.py: 75db709cf39dec5a963b41e47180cc53cfaae999f64ddb8c5ea3ffe10faad21f
- tests/test_market_structure_publish.py: b411533aa3476a2675699a2068f3af18de01ec26816c277ed884cb9379801e5d

Checkpoint is not release acceptance. Obtain complete seven-file packet with pinned hashes for independent Claude review and Linux/Python 3.12 validation. Review observed R2 downloader daemon-thread timeout (caller wait bounded, underlying request not cancelled), aggregate retry budget versus nine-minute job deadline, production numeric representation contract especially volume, pre-download/final ref boundaries and test completeness. Do not silently relax exact parity; full canonical history identity and lane recovery remain P0.2. No changes to live system or workflow triggers authorized. Documentation only.


### 8.36 P0 R2 independent source acceptance — deployment gates remain (2026-11-28)

User supplied completed Claude static audit transcript. Seven raw file hashes verified before and after the 77,017-byte single source/test packet. Claude verdict ACCEPT for source only: zero critical, zero high, three medium, seven low, four informational findings. Windows 47/47 is the prior local run, not a new Claude execution. Literal Write/ExitPlanMode markup is response text, not proof of tool invocation; wrapper reports a saved audit text file. No actual isolation or deployment established.

M1: sequential retry upper budget 558 s exceeds 540 s workflow deadline; require a monotonic aggregate budget with reserve for Git/build and explicit timeout failure. M2: publish uses system python3 while tests pin 3.12; align runtime. M3: exact parity is Decimal, but analysis float conversion may silently lose input price precision; preserve existing explicit heuristic rounding while rejecting unsupported input price precision or documenting a verified numeric contract. Low findings: numeric string contract, HTTPException diagnostics, redirects/Retry-After, uncancelled daemon requests, Git command timeouts, uncovered stale/short/history mismatch/response length/retry budget cases, future bars. Prioritize bounded concrete deployment blockers; avoid expanding P0 into new architecture. Preserve R2 and original backup. Require Linux/Python 3.12 runtime tests, producer numeric representation and safe push compatibility checks, exact trigger name, branch/ruleset verification if accessible, explicit deployment approval and read-only parity evidence before live changes. Full canonical history identity remains P0.2. No production code changes, workflow triggers or permissions changes. Documentation only.


### 8.37 P0 R3 bounded remediation authorized (2026-11-28)

Human directed continuation after R2 source ACCEPT. Preserve exact R2 seven-file baseline. New isolated R3 candidate limited to M1 aggregate monotonic download deadline (300 seconds, reserve for Git/build), M2 production Python 3.12 pin aligned with test workflow, M3 reject prices not preserved by Decimal(repr(float(value))) before analysis while retaining exact Decimal OHLCV gate and existing documented heuristic rounding. Add focused regressions for those changes and directly relevant L6 gaps; keep all prior tests and fixture-only network/Git constraints. Do not claim that caller timeout cancels underlying HTTP requests; no broad architecture expansion or changes to producer/consumer contracts. Windows full regression and Linux/Python 3.12 runtime validation plus static review required; production numeric representation, workflow trigger and push compatibility remain deployment gates. No live code, main, workflow triggers, permissions or credentials changes. Documentation only.


### 8.38 P0 R3 Windows regression checkpoint (2026-11-28)

User supplied complete R3 transcript. Five modified and two unchanged files; normal Windows Python 3.13 full offline discovery 60/60 OK in 58.226 seconds, exit 0; wrapper reports unchanged seven hashes across tests and R2 baseline preserved. Codex sandbox 45/60 passed (all 13 new regressions), 15 fixture setup errors due to dubious ownership at symbolic-ref after removal of the fixture-local safe.directory exception. Normal Windows run passed without that exception. Temporary Git pushes/rejections are fixture activity. Final raw SHA256 pins from wrapper (use these rather than the malformed publisher hash in Codex prose):
- .github/workflows/publish-market-structure.yml: faccf16ac97398afd30328ab03444c9f5d09ad7778a1f027686344b68c567cb9
- .github/workflows/test-market-structure.yml: ec219c85b531229c5ab71d1998300bfd8f69029d28050bdffb3b6351fd6566e4
- build_market_structure.py: e531c68261f547b892d5c0e0743eaed57333de8e2cfa6a7da093e424d83742a6
- market_structure.py: 5749c87651befd5123768bbffa379db1751983ed609842464c3d476fb84bd454
- scripts/market_structure_publish.py: fb59942f0e5967c9902d25127635e5cf3aead20718c22e6e8a08c4a04a15762b
- tests/test_market_structure.py: 0438ccfb9d90e82b1e2798029a7fee30837533d45619f785b2a6352d380b8c1a
- tests/test_market_structure_publish.py: 45defd8edb2ff9344e629047f40cfba3055852ec77d2dcba2013d3d8bb2cb489

Observed patches implement shared 300-second monotonic download budget, min(60,remaining) wait, Python 3.12 publish workflow, Decimal shortest-roundtrip price check before heuristic float analysis; exact OHLCV gate retained. The price check does not mean binary float arithmetic is exact. Underlying daemon requests may outlive caller timeout; file writes are checked before each, not atomic batch or hard wall-clock cancellation. Need independent R3 source review of actual pinned files, Linux Python 3.12 runtime and current-base full tests, verified producer representation and read-only parity evidence, production trigger and push compatibility before release. No deployment approval or live changes. Documentation only.


### 8.39 R3 uploaded-source audit and independent Linux checkpoint (2026-11-28)

Seven-entry uploaded ZIP independently matched all seven 8.38 SHA256 pins; archive SHA256 6f8d1f0900bb637d2fec445993c37ceae6eca3359b18bceb4faca3caf61e8cc5. Reviewed complete publisher, builder, structure detector, workflows and test sources. Independent Linux system CPython 3.13.5 / Git 2.47.3, fixture-only file transport: all 60 tests passed in 5.862s, exit 0; all seven source bytes unchanged afterward; five Python files parse with 3.12 grammar. First run using the virtual-environment interpreter showed CLI test failures and exceeded command timeout; exact cause not established, do not count that run as passed. System interpreter run succeeded without source changes. Python 3.12 runtime not installed in audit environment; runtime acceptance remains open. Confirmed M1-M3 implementation, with residual non-atomic local history writes, daemon request lifetime and float arithmetic limitations; these do not justify claiming hard cancellation or complete numerical exactness.

Read-only main comparison pinned 4a51b97542fbf9eb0087c65750c192fb8dda9800: 242 commits ahead of original P0 base, only two data JSONs listed as changed. Producer workflow name matches R3 trigger. Six market groups READY, nested candle schema; published volume values show long decimal representations, requiring genuine same-close read-only history parity evidence rather than tolerance assumptions. Producer workflow downloads and preserves raw response bytes when content changes. Actual history responses and branch protection/push permission compatibility not verified. Next: R3 independent Claude review of pinned archive, Linux Python 3.12 runtime and full current-base suite, production read-only parity and release gate. Preserve existing R3 baseline; no live changes, workflow triggers or deployment. Documentation only.


### 8.40 R3 independent final source ACCEPT — freeze candidate (2026-11-28)

User supplied completed Claude static audit of the exact seven-file archive pinned in 8.39. Wrapper verified archive before and after review, printed all seven matching raw SHA256 pins, and reported baseline preserved. Claude source verdict ACCEPT, no release-blocking source defect, six optional findings: uncaught HTTPException diagnostics, deadline masking original permanent error, empty timeout diagnostic, test workflow timeout absent, action tags instead of immutable SHA, Python patch-version drift. Known daemon lifetime, non-atomic local history writes, and heuristic float arithmetic limitations remain documented. Prior 60/60 Windows and 60/60 Linux Python 3.13 runs are evidence from earlier checkpoints, not fresh Claude runtime tests. No R4 planned absent concrete blocker; logically freeze R3 exact archive. Deployment gate remains closed: actual Python 3.12 runtime, full current-base regression, genuine same-close provider OHLCV parity, workflow and branch/ruleset push compatibility, explicit human release approval. No main/live changes, real workflow trigger, permission changes or deployment authorized. Documentation only.


### 8.41 R3 production acceptance preflight — read-only (2026-11-28)

Verified unchanged R3 archive and all seven raw file pins. Main remains 4a51b97542fbf9eb0087c65750c192fb8dda9800 (242 commits ahead of P0 base, comparison lists only two data JSON files). Branch summary reports protected=false and protection.enabled=false; repository rulesets collection returned empty, effective branch rules endpoint unavailable and detailed branch-protection endpoint 403. This is partial permission evidence, not proof of R3 push authorization. Read-only Actions listing returned completed successful Market Structure workflow run 46184454081 at 20:04 UTC (existing engine, not R3). Scheduled Market Data result found in the queried page is successful run 46152021900 at 13:55 UTC; not asserted to be latest. Pinned Worker source uses JavaScript Number conversions for OHLCV on both market and history endpoints, but separate upstream fetches can differ; deployed source identity and actual parity unverified. History endpoint truncates to 300 bars; R3 checks entire supplied closed history, whereas Worker checks its last 250 for continuity. Current audit environment has Linux Python 3.13.5, not 3.12. Prepared a read-only local probe for existing Windows/WSL Python 3.12 availability and exact same-close R3 parity against the pinned GitHub market snapshot using at most three history GETs, isolated temporary bare Git fetch and no publication; probe syntax checked only, actual run pending. If main or closure advances, treat result as inconclusive and refresh pin. No R3 changes, production workflow triggers, permissions changes or deployment. Full current-base regression and actual 3.12 runtime still pending.


### 8.42 R3 production read-only OHLCV parity PASS (2026-11-28)

User supplied completed local acceptance probe transcript. Windows and WSL Python 3.12 both NOT AVAILABLE / NOT VERIFIED. R3 archive verified and preserved. Pinned main 4a51b97542fbf9eb0087c65750c192fb8dda9800, market snapshot SHA256 4ad2c41120b1660ffdb0ecfeecf83b5b056103df66d17109369b810c2040193a. Actual same-close latest OHLCV parity passed 6/6 BTC/SOL groups, zero issues; closed history counts per symbol 300 hourly, 299 four-hourly, 259 daily (1716 total). Same close window and main unchanged both true. This is one observed real-data window, not full historical source identity or future parity assurance. No production publication reported. Preserve R3. Remaining gates: actual Linux Python 3.12 runtime and full current-base offline regression; detailed effective push permissions only partially verified. Obtain explicit approval for any installation, isolated remote CI/branch or PR creation, or deployment. No live changes or workflow triggers. Documentation only.


### 8.43 R3 Python 3.12 and full Engine regression PASS (2026-11-28)

User supplied complete isolated WSL acceptance transcript. Runtime CPython 3.12.12 x86_64, asset cpython-3.12.12+20260203-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz, expected and observed SHA256 5164e8ddfca4b0b04a160e11bf411bc453e6c2f8f111f6a9bbd152a1b1a6d7b4. R3 archive verified 7/7 and preserved, same archive SHA256 as 8.39. Pinned Engine base 4a51b97542fbf9eb0087c65750c192fb8dda9800 with seven R3 overlay files, 69-file source inventory preserved. Focused R3 60/60 in 5.871s; full Python unittest discovery 128/128 in 7.351s (includes R3 60 plus 68 E5J/E5K/E5L/E5M/E5N/E5O tests). Test and acceptance exit codes 0. Expected local fixture Git rejections are successful negative controls, not production publication. This is actual local Linux Python 3.12 execution, not GitHub-hosted CI or full live research verification; JavaScript and live integration tests are not included. Prior real provider parity 6/6 was a single measured window. Preserve R3 exact source. Next: read-only final release preflight, current main comparison, review effective permissions and prepare explicit separately approved isolated branch/PR CI and subsequent release/rollback/monitoring plan. No production write, workflow trigger, permissions change, commit/push/PR/merge outside authorized documentation branch. Do not treat technical regression pass as deployment authorization.


### 8.44 Controlled release preparation authorized (2026-11-28)

User requested proceeding to publication after the staged PR/CI proposal. Treat this as approval to begin controlled release preparation, not permission to bypass CI or merge before the next release decision. Reverified the uploaded R3 ZIP and seven file SHA256 pins. Read-only main remains 4a51b97542fbf9eb0087c65750c192fb8dda9800 (identical to the tested base); branch summary protected=false and repository rulesets empty, detailed effective protection not previously accessible. R3 production workflow has a main-only push trigger, so merging can immediately start production publication. Before any remote branch/PR write, inspect full pinned workflow trigger inventory for unintended research/live runs, verify candidate is one direct child of tested base and contains only exact seven accepted source changes, no data JSON modifications. Local candidate preparation helper created, syntax checked; actual Windows execution pending. This helper fetches the pinned base into a separate bare Git repository, uses raw blob/index plumbing to avoid newline conversion, checks 69-file candidate tree and all seven hashes, creates local commit object and prints trigger inventory. No branch push or PR yet. Direct container network unavailable; bulk connector workflow scan exceeded call limit, hence local inventory approach. Next after verified preflight: separate release branch, read-only PR CI, exact diff/CI review, rollback and observation plan, explicit merge decision. No main change, production dispatch, permission change or live publication. Documentation only.


### 8.45 Local R3 release candidate preflight PASS (2026-11-28)

User supplied successful preparation transcript. Local candidate a0103cf43fcd05648959518e83e71a5e7eb7af98, tree ccb8fcbf6330236412d2a4bc606b7c76d6d8bab0, direct parent tested base 4a51b97542fbf9eb0087c65750c192fb8dda9800. All 69 tree entries verified; exactly the seven accepted source paths changed, all seven raw hashes match. Archive preserved. Main unchanged at final check, independently rechecked through connector with no intervening diff. Parsed all 51 reported workflow trigger blocks: no pull_request_target; only Test BTC SOL Market Structure directly matches the proposed release-branch push and PR changed paths. Other PR regressions are path-filtered and were already covered by local 128/128 Python suite. No reported workflow_run listener for this test workflow. Main merge changes the structure publisher workflow itself, which can immediately run production and subsequently wake the existing V9 prestart consumer; consumer success and capture-window guards remain unchanged. No remote ref write or workflow dispatch occurred during preparation. Prepared a syntax-checked local release-branch push helper for the exact candidate, rechecking full tree, archive, parent and remote main immediately before a single ordinary non-force push only to refs/heads/release/atlas-p0-r3-a0103cf. Actual push and CI remain pending. No main merge, permission changes, production dispatch or automatic retry. Documentation only.


### 8.46 Release branch preflight stopped on normal main data advance (2026-11-29 local)

User reported STOP: MAIN MOVED before release push. Read-only connector confirmed main ebbdb4e91e30704ad79b21d26de228219f3e605a, two commits ahead of tested base 4a51b97542fbf9eb0087c65750c192fb8dda9800, behind zero, only market_data.json and market_structure_data.json changed. No R3 source regression indicated. Retain immutable tested candidate a0103cf43fcd05648959518e83e71a5e7eb7af98 rather than repeatedly rebuilding a source-only release branch on moving generated data. Updated only the local release helper (V2): fetch main, require tested base ancestry, identical full source inventory except the two allowed data blobs with unchanged modes, check exact remote main at preflight, verify seven candidate blobs and pinned tree/parent, single ordinary push to the existing intended isolated release branch name. No force, merge, main publication or manual dispatch. If main moves after push, require renewed review before PR/merge. The PR must preserve current data JSONs, verify the exact seven changed source paths and pass CI before separately authorized merge. This change is to the isolated release helper only, not R3 production publisher's strict main pinning. V2 syntax checked, runtime/push pending. Documentation only.


### 8.47 R3 release branch pushed, GitHub CI PASS, PR #13 opened (2026-11-29 local)

User V2 helper transcript confirms ordinary push of exact candidate a0103cf43fcd05648959518e83e71a5e7eb7af98 to release/atlas-p0-r3-a0103cf, 69/69 inventory, 7/7 raw source hashes, archive preserved, main unchanged at ebbdb4e91e30704ad79b21d26de228219f3e605a. Independently verified remote head, tree ccb8fcbf6330236412d2a4bc606b7c76d6d8bab0 and sole parent 4a51b97542fbf9eb0087c65750c192fb8dda9800. GitHub push CI run 46190280253, job 141119256273: actual CPython 3.12.16, 128/128 in 8.731s, successful. Opened PR #13 under user's controlled release authorization, no auto-merge. PR head exact candidate, base ebbdb4e91e30704ad79b21d26de228219f3e605a, seven source paths only; synthetic merge commit 16afaf1d1da2358c450f6e4f90367cf5e5a63dbc tree verified against both parent trees, all seven exact candidate source blobs/modes and both current data JSONs preserved; no other tree changes. PR mergeable true, CI run 46190436421 in progress at first check. No actual merge or manual production dispatch. Release branch push permissions established, detailed effective main permissions remain partly inaccessible. Before explicit merge decision, require PR CI success and recheck latest main/candidate/merge-tree data preservation. Rollback plan: authorized source-only revert preserving latest data and research commits, no force or automatic rollback; verify first production run and expected downstream V9 prestart behavior, six READY closes, output-only commit/no-op and research continuity. Documentation only.


### 8.48 PR #13 merged; first production run fail-closed HTTP 403 (2026-11-29 local)

PR CI run 46190436421/job 141119742218 passed 128/128 in 8.677s on CPython 3.12.16; user merged PR #13 at 2026-11-28 21:14:52 UTC. Merge commit 7c635792375a2fd29ef4e34eda7272e198c8439b verified against premerge main ebbdb4e91e30704ad79b21d26de228219f3e605a and candidate a0103cf43fcd05648959518e83e71a5e7eb7af98: exact seven source blobs/modes, both existing data blobs preserved, 69 files, no unrelated delta. Postmerge main CI run 46190597528 passed 128/128 in 8.823s on CPython 3.12.16. First production Structure push-triggered run 46190597652/job 141120259710 checked out merge commit and failed in publisher with "Market structure publication stopped: HTTP Error 403: Forbidden" at 21:14:59 UTC, exit 1. No candidate publication demonstrated. At merge both existing market and structure snapshots retained all six READY groups and matching closes (1H 21:00 UTC, 4H 20:00 UTC, daily 00:00 UTC). R3 production uses urllib.request.urlopen(url, timeout=...), whereas previous publisher used curl; local real parity and mocked CI did not establish real HTTP transport from GitHub runners. Exact 403 origin/cause unknown, including possible edge/request-client policy; not established as GitHub write permission failure. Do not weaken security, suppress 403, retry forbidden requests, change source or manually dispatch until a separately approved diagnostic/repair plan. Existing V9 prestart run 46190612343 skipped after merge; other V9/E5I/V7 chain runs successful, pending runs remain. E5D run 46190624286 observe job 141120344612 separately failed E5C_SOURCE_HOURS_NOT_ALIGNED, append skipped; causal relationship to R3 not established. R3 source deployed, operational acceptance OPEN. Next inspect Cloudflare security/request events and authorized minimal read-only GitHub-runner transport diagnostics comparing documented permitted client behavior, preserve all guards; if ongoing stale output, consider separately approved source-only revert with data preservation. No additional main writes, manual dispatch, security or permission changes made by assistant. Documentation only.


### 8.49 Incident diagnosis — transport comparison and E5D recovery (2026-11-29 local)

Read-only main remains merge 7c635792375a2fd29ef4e34eda7272e198c8439b. Previous production Structure run 46189681002 completed via curl and pushed ebbdb4e at 21:04:37 UTC; first R3 run at 21:14:59 UTC failed urllib HTTP 403 before candidate publication. Pinned Worker source maps non-429 upstream HTTP errors, including upstream 403, to response 502, and its history path has no explicit 403 response; deployed Worker identity and actual edge/request policy not verified. Client/runner/edge policy is a hypothesis, not confirmed cause. No interval or response headers in failed publisher log. E5D run 46190674899 succeeded as a fail-closed attempt (source hours disagree, no observation); subsequent run 46190734978 both jobs succeeded and recorded NEW_POST_ACTIVATION_HOURLY_SOURCE_OBSERVED_NOT_ENTRY, stored observation true, live signals 0. Therefore earlier source alignment issue cleared in that observed cycle, not proof all research is healthy. Identified existing unchanged .github/workflows/test-live-history.yml, contents: read, manual dispatch, 8-minute limit, curl GET for three history intervals and root endpoint, writes only runner /tmp, validates closed history through current analyze; no publication command. Propose one user-authorized manual run on main as bounded diagnostic, compare with existing urllib failure and inspect Cloudflare request/security logs for actual block reason; separate runner/time means curl success alone is not conclusive. No dispatch, code changes, permission changes, rollback or bypass performed. Operational acceptance remains open. Documentation only.


### 8.50 Existing read-only live-history diagnostic PASS twice (2026-11-29 local)

User ran existing Test Live BTC SOL History and Structure workflow manually. Runs 46190918217 and 46190960322, jobs 141121265460 and 141121398350, both successful on exact merged main 7c635792375a2fd29ef4e34eda7272e198c8439b. Both logs confirm curl history GET and current R3 analyze success in all six groups: 300 hourly, 299 four-hourly, 259 daily closed bars per symbol, matching expected closure times 21:00, 20:00 and 00:00 UTC respectively. Root endpoint six READY groups. Main independently unchanged. This test uses current analysis engine but not full pinned builder/publisher or exact cross-endpoint parity; it does not establish R3 production push success. Compared with earlier urllib 403, evidence strongly narrows diagnosis to transport/access conditions; separate runners/time and lack of edge logs prevent proving client identity as sole cause. Proposed next step: confirm allowed HTTP client behavior with service owner/Cloudflare logs and, subject to explicit scope approval, isolate a minimal transport repair retaining all R3 integrity, timeout, retry, size, freshness and race protections; no 403 bypass, no automatic fallback/retry on denied requests, no Cloudflare security relaxation. Retain original R3 archive and compare source-only changes, focused regressions, full CI and read-only actual transport validation before separately approved release. No live source changes, additional dispatch, permission changes or rollback by assistant. Operational acceptance still OPEN. Documentation only.


### 8.51 R3.1 isolated transport hotfix development authorized (2026-11-29 local)

User explicitly approved R3.1 isolated development following 8.50. Reverified original R3 ZIP SHA256 6f8d1f0900bb637d2fec445993c37ceae6eca3359b18bceb4faca3caf61e8cc5 and all seven entry pins. Prepared local Codex development wrapper with exact two-file scope: scripts/market_structure_publish.py and tests/test_market_structure_publish.py; remaining five files must be byte-identical. Candidate design restores established project curl transport as the single implementation, contingent on service-owner/access-policy confirmation before release, not a fallback after a denied request. No UA impersonation, security bypass, credentials, 403 retry or weakened TLS. Preserve 300s aggregate budget, <=60s attempt, three attempts and transient allowlist, 8 MiB bounded body/diagnostics, child termination/reap, raw bytes, no history publication on failure, all exact OHLCV and Git/closure/race safeguards. Require adaptation of all original transport and CLI fixtures with no actual market/network calls, retain 60 logical regressions and add targeted transport denial/size/timeout tests. Wrapper creates new isolated workspace, verifies inventory and scope, Python 3.12 grammar, independent local focused tests (>=60, exit 0), source preservation and candidate ZIP only on pass. Wrapper syntax and original pins verified; Codex implementation and test execution pending, no claim of OS-level isolation or runtime validation yet. Candidate must undergo independent Claude audit, actual Linux 3.12 and full Engine regression, permitted live read-only transport validation and separate release approval. No main change, release push, workflow dispatch, Cloudflare policy change or rollback by assistant. Documentation only.


### 8.52 R3.1 first Windows regression rejected; isolated correction prepared (2026-11-29 local)

User supplied independent Windows regression tail: 70 tests in 52.185s, FAILED (failures=7, errors=1), exit 1, wrapper reported R3 archive and candidate preserved, candidate retained locally and no acceptance ZIP. Seven assertion failure records arise from three CLI test methods (five invalid-input subtests), all blocked at the legitimate Git invocation by generated sitecustomize subprocess audit guard ("Unexpected executable in publication test"). Exact Windows identity/argv mismatch requires source inspection; not a demonstrated production Git failure. Separate missing-history test expected FileNotFoundError, but new download_history wrapped it as OSError. No release approval. Prepared syntax-checked correction helper copying the failed candidate into a fresh isolated folder, verifying original archive pins and five untouched paths, preserving both originals, retaining original two-file transport scope. Codex tasked to correct fixture executable identity handling without weakening deny-by-default/network guard, preserve original missing-file semantics and all 70 logical regressions (including 15 Git fixture tests), inspect concrete transport defects, rerun independent offline Windows suite, provide actual source packet and ZIP only on pass. Actual candidate source not attached and correction not yet executed; cannot accept implementation or prove OS isolation. Access policy/real runner transport acceptance and independent Claude review remain pending. Latest workflow-specific read request rejected by connector; no new production status asserted. No main/source/permission/Cloudflare changes or manual dispatch. Documentation only.


### 8.53 FIX2 regression rejected; stability-first pause (2026-11-29 local)

User questioned further changes to the previously protected working mechanism. Subsequent supplied FIX2 transcript shows normal Windows Python 3.13.17 independent run: 73 tests in 52.898s, seven failure records across three CLI test methods (including five invalid-input subtests), no errors, exit 1. All fail with "Invalid market structure publisher arguments"; displayed test diff invokes python -c with runpy.run_path and leaves the script path as an extra argv entry, consistent with the failure. Missing-history test now passes; 26 download tests and standalone CLI guard test pass. Codex sandbox run separately had 15 Git ownership setup errors, not present in the normal run. Reported two-file scope and five unchanged R3 hashes; publisher SHA256 6d338a88d9f54b6c111aa7a83cc323b74a467f5315a5cff80f7ad9163bde3519, tests SHA256 99a2f615c158adc955b99679922243ce2fbba1aefca068973bea6baa4fa25814. Original failed candidate and R3 archive reported preserved. Full FIX2 source packet not supplied, no source acceptance or release. Independently verified main remains 7c635792375a2fd29ef4e34eda7272e198c8439b; scheduled Market Data run 46192312020 succeeded at 21:34:58 UTC with fresh unchanged data, downstream Structure run 46192332895 failed again with HTTP 403 at 21:35:10 UTC. Both committed data snapshots still six READY groups with matching 21:00/20:00/00:00 UTC closes in the observed window; future freshness not guaranteed. Production issue persists. Pause further hotfix iterations rather than extend complexity. Recommend separately authorized source-only revert of PR 13, preserving generated data and other commits, to restore previously successful transport, with explicit acknowledgment that this also removes R3 integrity protections and restores earlier publication race risk; verify rollback diff and live success before calling recovered. Alternative retain R3 and resume isolated repair only with explicit approval. No rollback, main change, workflow dispatch or permissions change performed. Documentation only.


### 8.54 User-authorized stability rollback completed; first live run PASS (2026-11-29 local)

User explicitly approved returning to pre-R3 working publication after repeated production HTTP 403 and rejected isolated FIX2. Main was still exact PR #13 merge 7c635792375a2fd29ef4e34eda7272e198c8439b. Verified all 69 entries and seven inverse source changes, no intervening changes and identical two generated JSON blobs. Created direct child rollback commit 89995eb06b207d0a91056fcaa6bed770f645b6b0 pointing to the exact original premerge tree c8584e4918a7520f0cd5c770d3a0c8ef524633e1 (67 files). Updated main using non-force expected-head ref update, verified actual main and exact tree afterward. Chose direct forward revert rather than a separate rollback branch because the old production workflow lacks a branch filter on its push event; avoid an unintended branch-triggered production write. No history rewrite, no deletion of R3 release branch/archive, no generated data modification, no manual dispatch or permissions change. Two files originally introduced by R3 are absent from restored tree as expected. Automatic main test run 46192985803 passed 73/73 in 1.633s. Automatic production Structure run 46192985819 succeeded at 21:43:04 UTC, "Market structure data unchanged; no commit", confirming transport/build/no-op in the existing close window; a new-candle publication is still unverified. Main remains rollback commit. R3 and R3.1 development frozen; old R3 integrity and concurrent-publication protections are no longer deployed, earlier race risk restored. 403 exact edge-policy cause remains unproven. Monitor subsequent naturally scheduled new-close publication without further development; no claim of continuous health or full research audit. Documentation only after rollback.


### 8.55 Read-only post-rollback operational checkpoint (2026-11-30 21:48 UTC)

Read-only inspection after the 8.54 stability rollback. The docs branch was still at the 8.54 checkpoint before this documentation-only update; production main was independently observed at 3855f41483587c2fd6ea8bab2e991cf8c4486caf (2026-11-30 21:04:41 UTC), whose only changed path is market_structure_data.json.

- The latest Market Data snapshot has checkedAtUTC 2026-11-30T21:04:27Z. All six BTC/SOL 1H, 4H and Daily groups are READY. Latest close times are 21:00Z (1H), 20:00Z (4H) and 00:00Z (Daily). The six Structure groups are also READY and their lastCloseTimeUTC values match those Market Data close times after timestamp normalization. This confirms close-time alignment only; it does NOT prove candle-by-candle OHLCV equality. Market Data reports 335 1H candles per symbol while Structure reports 300, so do not infer full history parity from matching close times.
- The Market Data run that produced the inspected snapshot was workflow_dispatch run 46512784225 (21:04:17Z); its downstream Structure workflow_run 46512831341 succeeded (21:04:34Z–21:04:45Z), and main commit 3855f414... changed only market_structure_data.json. The workflow YAML still contains cron 5,20 * * * *; however, the latest relevant Market Data/Structure run history inspected showed workflow_dispatch/workflow_run events, not a schedule-triggered Market Data run. Treat the 21:00Z publication as manually initiated, not proof that natural scheduled execution has recovered. The next 22:00Z 1H close was still pending at this checkpoint.
- E5D run 46515092456 completed successfully at 21:17Z and recorded the 21:00Z source hour as NEW_POST_ACTIVATION_HOURLY_SOURCE_OBSERVED_NOT_ENTRY. It reported zero new BOS watches, zero selected retests, no pending/open hypothetical paper position, no live opportunity, no orders and no user alerts. Its cross-witness reports BTC/SOL 1H/4H/Daily OHLCV match; ETH remains 4H/Daily context only, without full independent 1H/4H OHLCV proof.
- ZQI backup run 46518211353 completed successfully at 21:35Z. The observer reported OBSERVATION_ALREADY_ACCOUNTED for 2026-11-30T21:00:00Z and created a 24-hour coverage snapshot. The immutable observation for that hour is NO_NEW_STRUCTURE_EVENT with zero events. This is an observation result, not evidence of a trading signal or profitability.
- The independent V9.1 source-lag monitor record at 2026-11-30T21:35Z reported overall STALE, with BTC/SOL and ETH each five closed hours behind: last verified close 16:00Z versus expected 21:00Z. New signals remained disabled; no orders or paper-account modifications were enabled. This is a distinct V9.1 source freshness issue and must not be confused with the fresh 21:00Z main Market Data/Structure snapshot.
- Decision remains stability-first: no production source, workflow, strategy, paper-account, alert, permission or security changes. P0's canonical immutable snapshot, atomic publication and independent-lane architecture is still incomplete; the 8.54 rollback restored the earlier publisher but also restored its previously documented concurrency/rebase risk. Do not restart R3/R3.1 or perform manual dispatches as an automatic remedy.
- Next read-only checkpoint: verify the naturally scheduled 22:00Z close and its actual schedule-triggered Market Data run, then confirm six READY groups and downstream Structure close-time alignment. Continue to track V9.1 lag independently. A green workflow alone is not proof of a captured observation; do not infer OHLCV parity without inspecting the exact data.

No production main or research strategy files were changed in this checkpoint. This entry is documentation-only and records observed state, not a claim of continuous health or full research performance validation.
