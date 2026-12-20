# ATLAS Agent Team — Canonical Architecture

## Scope

This is the twelve-role ATLAS specialist system. External conversational assistants and model providers are not specialist roles in this roster. They may only be considered later as optional infrastructure adapters; they do not replace, rename, or expand these twelve agents.

## Topology

```text
                         USER
                           |
                    ATLAS SUPERVISOR
                           |
          +----------------+----------------+
          |                |                |
        DATA             ANALYSIS         RESEARCH
          |                |                |
      Data Agent        SMC Agent       Research Agent
      Health Agent      Trend Agent     Backtest Agent
      Repair Agent      Macro Agent     Optimizer Agent
          |                |                |
          +----------------+----------------+
                           |
                       RISK AGENT
                           |
                       AUDIT AGENT
                           |
                     DECISION & REPORT
```

## Twelve specialist roles

| Agent | Responsibility | Required evidence / output |
|---|---|---|
| Data | Collect BTC, ETH, SOL market observations | Timestamped OHLCV, source and commit provenance |
| Health | Detect missing, stale, malformed or divergent observations | Per-symbol and per-timeframe health status |
| Repair | Diagnose data incidents and propose safe recovery | Reproducible discrepancy calculation; never edits production automatically |
| SMC | Interpret BOS, CHoCH, OB, FVG and liquidity where supplied | Event-level structure evidence; unavailable fields stay unknown |
| Trend | Compare Daily, 4H and 1H regime | Indicator values, timeframe bias and conflict flags |
| Macro | Assess sourced macro/news context | Timestamped facts, source links and uncertainty; no unsupported bias |
| Research | Turn failures and observations into falsifiable hypotheses | Versioned hypothesis, rationale, expected effect and invalidation |
| Backtest | Test frozen hypotheses against historical candles | Fees/slippage, out-of-sample results, drawdown and reproducible dataset hash |
| Optimizer | Test parameter stability, not merely peak returns | Walk-forward/holdout robustness and overfit diagnostics |
| Risk | Independently apply configured risk constraints | Explicit pass/hold/veto and reason; no implicit default limits |
| Audit | Independently verify provenance, calculations and permissions | Recomputed checks, failed checks and immutable run record |
| Supervisor | Assign work, reconcile disagreement and produce final report | Agent status matrix, unresolved conflicts and decision rationale |

## Non-negotiable controls

1. Data quality is a hard prerequisite. Missing, stale or contradictory data cannot be converted into a tradeable signal.
2. Each agent reports its own evidence, source timestamp, source revision and limitations.
3. A missing field is UNKNOWN/UNAVAILABLE, never a guessed value.
4. Repair proposes and tests; it does not silently modify production data or strategy code.
5. Research hypotheses are frozen before backtests. A separate holdout period is not used for tuning.
6. Risk can veto independently. Audit can veto independently. Supervisor cannot override either veto.
7. No agent in the experimental team can place orders, change V7/V9.2, edit the production ledger or send user alerts.
8. Main and existing production workflows remain unchanged until explicit review and acceptance.

## Delivery status

| Phase | Scope | Current status |
|---|---|---|
| 1 | Data Health, Repair, Audit and first Supervisor decisions | Implemented on main / covered by isolated shadow |
| 2 | Supervisor bridge and reconstructible shared memory | Implemented on isolated feature branch; CI and shadow run passed |
| 3 | SMC, Trend and Macro analysis roles | SMC/Trend implemented; Macro module exists but remains partial until a reliable point-in-time feed is available |
| 4 | Independent Risk and Audit roles | Implemented in read-only shadow; Risk correctly holds without an explicit policy; Audit independently checks provenance and permissions |
| 5 | Research, Backtest and Optimizer | Evidence-gated modules and tests implemented; Research creates untested hypotheses; Backtest/Optimizer block until a source-pinned closed-trade dataset is supplied |
| 6 | Multi-period parallel comparison and integration decision | Fail-closed human-review gate implemented; promotion remains blocked until 24 valid shadow runs, source-pinned holdout evidence, Risk/Audit pass, Macro context and conflict-free reviews exist |

## Current implementation boundary

The current SMC implementation reads recorded BOS/CHoCH only. OB/FVG/liquidity are explicitly unavailable unless the validated source provides them. Trend is an indicator-based context summary, not an entry signal. Macro currently accepts a timestamped `macro_context.json`; no live macro/news provider is wired in. Risk refuses to approve candidates until a user-defined `risk_policy.json` exists. These are deliberate fail-closed boundaries, not completed autonomous intelligence.

## Phase 5 acceptance criteria

- Hypotheses include a unique ID, rationale, exact rule, target assets/timeframes, expected mechanism and invalidation.
- The backtest pins source commits and dataset hashes, uses only closed candles, models fees/slippage/funding, and prevents look-ahead.
- Train, validation and untouched holdout windows are separated before optimization.
- Optimizer reports parameter sensitivity, walk-forward stability and degradation versus baseline.
- No candidate advances on a single favorable metric or a single market regime.

## Phase 6 acceptance criteria

- Run old and experimental paths on the same closed-hour inputs for a predeclared observation window.
- Compare data availability, signal timing, false positives, missed events, drawdown and net performance under identical costs.
- Include BTC, ETH and SOL separately; do not hide a weak asset inside aggregate performance.
- Preserve immutable artifacts and independent audit results.
- Production promotion requires a separate explicit review; no automatic merge or activation.
