# Autoresearch program (AI harness)

This file is the **operating system for autonomous strategy research** in this repo.
It is modeled on [karpathy/autoresearch](https://github.com/karpathy/autoresearch): a small,
fixed evaluation harness plus **one editable experiment file** that an AI agent iterates on.

You (human) edit `program.md` over time. The agent edits **`strategy.py` only**.

---

## Mission

Improve **risk-adjusted alpha** of the tactical / opportunistic sleeve vs a fixed benchmark
(`CSPX.L`, ~S&P 500 proxy), using a walk-forward backtest with no lookahead.

This is research scaffolding for a quant-minded workflow — not live trading advice.

---

## The three files that matter

| File | Who edits | Role |
|------|-----------|------|
| `prepare.py` | **Human** | Fixed constants, watchlist, benchmark, data cache, hold/rebalance windows |
| `strategy.py` | **AI agent** | Scoring weights, thresholds, stops, position caps — the experiment surface |
| `evaluate.py` | **Human** | Fixed walk-forward backtest + metrics (do not let the agent edit) |

Orchestration:

| File | Who runs | Role |
|------|----------|------|
| `run_experiment.py` | Human or agent | One experiment → metrics JSON → **KEEP** or **DISCARD** vs champion |
| `program.md` | Human | Instructions you give Claude/Codex/Cursor before an autoresearch session |

Karpathy's repo uses `train.py` + a 5-minute GPU budget + `val_bpb`.
Here we use `strategy.py` + a fixed walk-forward protocol + **`risk_adjusted_alpha`**
(annualized alpha minus a drawdown penalty).

---

## Primary metric (higher is better)

```
risk_adjusted_alpha = alpha_annualized - 0.35 * |max_drawdown|
```

Where:

- `alpha_annualized` = strategy CAGR − benchmark CAGR over the backtest window
- `max_drawdown` = worst peak-to-trough on the strategy equity curve

The harness in `evaluate.py` computes this identically for every experiment so changes in
`strategy.py` are fairly compared.

---

## Fixed protocol (do not change mid-session)

Defined in `prepare.py`:

- Benchmark: `CSPX.L`
- Rebalance every **5** trading days
- Hold window **10** trading days per signal
- Stop loss **7%** below entry (from `strategy.STOP_PCT`)
- Transaction cost **10 bps** round-trip per position change
- Minimum **60** bars of history before a ticker is scored

The agent must **not** edit these during a research session; otherwise experiments are not comparable.

---

## Agent loop (one iteration)

1. Read `experiments/champion.json` (if present) for the current best score.
2. Propose a **small, hypothesis-driven** change to `strategy.py` only.
   - Examples: rebalance `TECH_WEIGHT` / `MOM_WEIGHT` / `RISK_WEIGHT`, tune `SCORE_THRESHOLD`,
     tighten momentum gates, adjust RSI penalties.
3. Run one experiment:

```bash
cd /path/to/swing-trader-ibkr
source .venv/bin/activate
python autoresearch/run_experiment.py
```

Or via CLI:

```bash
swing-ibkr autoresearch run
```

4. Read stdout JSON + `autoresearch/experiments/experiment_*.json`.
5. Verdict:
   - **KEEP** — `risk_adjusted_alpha` improved → champion updated, keep `strategy.py` changes.
   - **DISCARD** — revert `strategy.py` to the last champion (use git) and try another idea.

Log every iteration in your agent transcript: hypothesis → diff summary → metric delta → verdict.

---

## Prompt to start a session (copy into Cursor / Codex)

```
Read autoresearch/program.md and autoresearch/strategy.py.
Run `swing-ibkr autoresearch prepare` if cache is stale, then `swing-ibkr autoresearch run`.
If DISCARD, revert strategy.py and try a new small change.
Repeat for N cycles. Only edit autoresearch/strategy.py.
Summarize champion metric and what changed vs baseline.
```

For a periodic cron-style run (no agent loop), just run `swing-ibkr autoresearch run` and inspect
`experiments/log.jsonl`.

---

## What the agent may change (`strategy.py`)

- Agent blend weights: `TECH_WEIGHT`, `MOM_WEIGHT`, `RISK_WEIGHT`
- Entry strictness: `SCORE_THRESHOLD`, `MAX_POSITIONS`
- Stop: `STOP_PCT`
- Technical / momentum / risk sub-scores and their thresholds

## What the agent must NOT change

- `prepare.py`, `evaluate.py`, `run_experiment.py`
- Watchlist or benchmark inside `prepare.py` during an experiment batch
- Production files under `src/swing_trader_ibkr/` unless the human explicitly asks to promote
  a winning strategy into the main research pipeline

---

## Promoting a champion (human gate)

When a champion looks good **out of sample** and in live paper trading:

1. Manually port constants from `autoresearch/strategy.py` into `src/swing_trader_ibkr/research.py`
   (or refactor shared weights later).
2. Regenerate memos / site scorecard:

```bash
swing-ibkr research --watchlist "NVDA,MSFT,IONQ,EQQQ.L,XDWT.L"
swing-ibkr-gen-quick-wins
```

3. Deploy site if needed.

Autoresearch optimizes the **tactical signal**. Your 70/20/10 DCA plan still owns portfolio architecture.

---

## Periodic schedule (suggested)

| Cadence | Action |
|---------|--------|
| Weekly | `swing-ibkr autoresearch run` (refresh data if markets moved a lot: `--refresh-data`) |
| Monthly | Review `experiments/log.jsonl`, promote or reject champion |
| Quarterly | Human edits `prepare.py` watchlist / `program.md` research priorities |

---

## Artifacts

```
autoresearch/
  program.md           ← you are here (AI harness instructions)
  prepare.py           ← fixed data + protocol
  strategy.py          ← agent edits this
  evaluate.py          ← fixed backtest
  run_experiment.py    ← one cycle + KEEP/DISCARD
  cache/               ← Yahoo history cache (gitignored)
  experiments/
    champion.json      ← best run so far
    log.jsonl          ← append-only experiment log
    experiment_*.json  ← per-run detail (optional gitignore)
```

Site visualizations: run `swing-ibkr-gen-autoresearch` (or `swing-ibkr autoresearch run`) to write `portfolio-reveal-site/data/autoresearch.json`, then deploy — see the **Autoresearch Lab** slide.

---

## Relation to karpathy/autoresearch

| karpathy/autoresearch | this repo |
|-----------------------|-----------|
| `program.md` | `autoresearch/program.md` |
| `prepare.py` (fixed) | `autoresearch/prepare.py` |
| `train.py` (agent edits) | `autoresearch/strategy.py` |
| 5-minute train budget | fixed walk-forward windows |
| `val_bpb` ↓ better | `risk_adjusted_alpha` ↑ better |
| LLM trains nanochat overnight | LLM tunes tactical scoring periodically |

---

## Safety

- Backtests are simplified; survivorship and corporate actions are not modeled exhaustively.
- Past alpha does not guarantee future alpha.
- Keep autoresearch separate from live execution until a human promotes the champion.
