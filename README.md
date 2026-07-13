# alphaTrade

**Pitch:** alphaTrade is a small-budget swing-trading research stack for a 70/20/10 DCA plan: a news-driven watchlist feeds a rule-based scorer (technical + momentum + risk) that backtests and paper-trades a 10% opportunistic sleeve against the S&P 500, with everything journaled and published to a live dashboard. It’s not “pick one hot stock” — it ranks candidates every ~5 days, takes up to 3 above a conviction threshold, holds ~20 days with a 7% stop, and optimizes **risk-adjusted alpha** (return minus drawdown penalty), not raw hype numbers.

**Code to look at:**

| Area | Path |
|------|------|
| Tunable strategy (weights, threshold, stops) | `autoresearch/strategy.py` |
| Fixed backtest harness + benchmark | `autoresearch/evaluate.py`, `autoresearch/prepare.py` |
| News-driven universe | `src/swing_trader_ibkr/news_watchlist.py`, `config/news_themes.json` |
| Forward paper journal + rationale | `src/swing_trader_ibkr/paper_trial.py` |
| One-command pipeline | `run-pipeline.sh` |
| Live dashboard slides | `portfolio-reveal-site/app.js` |

Live site: [portfolio-growth-lab.surge.sh](https://portfolio-growth-lab.surge.sh)

## One-command pipeline

From repo root (after `pip install -e .` and `source .venv/bin/activate`):

```bash
./run-pipeline.sh
```

Same thing via CLI:

```bash
swing-ibkr-pipeline
```

This runs, in order:

1. `swing-ibkr news apply` — refresh theme watchlist from Yahoo news
2. `swing-ibkr autoresearch prepare` — cache prices for watchlist + benchmark
3. `swing-ibkr autoresearch run` — backtest, KEEP/DISCARD champion, write site JSON
4. `swing-ibkr-gen-quick-wins` — quick-wins scorecard for the site
5. `swing-ibkr paper-trial run` + `swing-ibkr-gen-paper-trial` — paper journal → Surge slide
6. Deploy to **[https://portfolio-growth-lab.surge.sh](https://portfolio-growth-lab.surge.sh)**

Useful flags / env vars:

```bash
# Re-download Yahoo history (slower; use weekly or after long gaps)
REFRESH_DATA=1 ./run-pipeline.sh

# US-only watchlist (for Alpaca paper)
ALPACA_NEWS=1 ./run-pipeline.sh

# Local only — no Surge deploy
SKIP_DEPLOY=1 ./run-pipeline.sh

# CLI equivalents
swing-ibkr-pipeline --refresh-data --alpaca-news
swing-ibkr-pipeline --skip-deploy --skip-news
```

Deploy only (regenerate autoresearch JSON + push site):

```bash
./deploy-site.sh
# or: ./deploy-site.sh portfolio-growth-lab.surge.sh
```

Manual deploy (same result, step by step):

```bash
cd /path/to/swing-trader-ibkr
source .venv/bin/activate
swing-ibkr-gen-autoresearch
swing-ibkr-gen-paper-trial
cd portfolio-reveal-site
./deploy.sh portfolio-growth-lab.surge.sh
```

`swing-ibkr-gen-autoresearch` must run from **repo root** (writes `portfolio-reveal-site/data/autoresearch.json`). `deploy.sh` runs from `portfolio-reveal-site/`.



## Command cheat sheet


| Goal                         | Command                                                                               |
| ---------------------------- | ------------------------------------------------------------------------------------- |
| **Full pipeline**            | `./run-pipeline.sh` or `swing-ibkr-pipeline`                                          |
| Deploy site only             | `./deploy-site.sh` (or manual steps in **One-command pipeline** above)              |
| IBKR connectivity            | `swing-ibkr status`                                                                   |
| Decision memo (manual TV)    | `swing-ibkr memo --watchlist "SPY,QQQ,..." --cadence-days 3 --monthly-budget 200`     |
| Agentic research memo        | `swing-ibkr research --watchlist "SPY,QQQ,..." --cadence-days 3 --monthly-budget 200` |
| News scan (preview)          | `swing-ibkr news scan`                                                                |
| News → watchlist             | `swing-ibkr news apply`                                                               |
| US watchlist for Alpaca      | `swing-ibkr news apply --alpaca-only`                                                 |
| Cache backtest data          | `swing-ibkr autoresearch prepare`                                                     |
| Refresh Yahoo cache          | `swing-ibkr autoresearch prepare --refresh-data`                                      |
| Score strategy (no champion) | `swing-ibkr autoresearch evaluate`                                                    |
| Backtest + KEEP/DISCARD      | `swing-ibkr autoresearch run`                                                         |
| Site JSON (autoresearch)     | `swing-ibkr-gen-autoresearch`                                                         |
| Site JSON (paper trial)      | `swing-ibkr-gen-paper-trial`                                                          |
| Site JSON (quick wins)       | `swing-ibkr-gen-quick-wins`                                                           |
| Start 20-day paper trial     | `swing-ibkr paper-trial init --days 20 --budget 20`                                   |
| Today's tactical picks       | `swing-ibkr paper-trial signal`                                                       |
| Advance paper trial          | `swing-ibkr paper-trial run`                                                          |
| Paper trial vs benchmark     | `swing-ibkr paper-trial report`                                                       |
| IBKR paper compare           | `swing-ibkr paper-trial ibkr`                                                         |
| Alpaca account               | `swing-ibkr alpaca status`                                                            |
| Alpaca orders (dry-run)      | `swing-ibkr alpaca execute --budget 20`                                               |
| Alpaca orders (submit)       | `swing-ibkr alpaca execute --budget 20 --execute`                                     |
| MCP server                   | `swing-ibkr-mcp`                                                                      |




### Do you pick one stock from the news watchlist?

**No.** The news scanner builds a **candidate pool** (e.g. PLTR, AMD, IONQ, MRNA, …). On each rebalance (~every 5 trading days), `strategy.py` scores **every** symbol in that pool and selects **up to 3** names with conviction ≥ 72, equal weight, ~20-day hold, 7% stop. You do not manually choose a single winner.

The **121% alpha** (or similar large numbers on the Autoresearch Lab slide) is a **historical backtest** on that volatile pool — not a forecast. It can spike when the watchlist tilts toward high-beta names (quantum, biotech headlines). Treat it as “did this rule set beat CSPX.L in the replay?” not “expect +121% forward.” The **3% alpha target** on the DCA slide is the long-run sleeve goal; paper trial (`paper-trial report`) is how you measure forward behavior.

Your **70/20/10 DCA** is separate: 70% core (VWCE/VUAA), 20% quantum satellites (IONQ, etc.), **10% opportunistic** uses this tactical system — budget ≈ €20/month on a €200 plan.

## Design Decisions



### 1) Execution starts with TradingView (manual)

- We start with TradingView paper/manual flow instead of broker API automation.
- Reason: lower setup friction, better chart-first workflow, faster iteration for discretionary swing decisions every 2-3 days.



### 2) Strategy is broker-agnostic

- Signal generation, portfolio sizing, risk rules, and journaling stay platform-neutral.
- Execution adapters can change later (`tradingview_manual`, `alpaca_paper`, `ibkr_paper`, `quantconnect`) without rewriting core strategy logic.



### 3) Cadence: every 2-3 days (not HFT)

- Research and ranking refresh cadence is every 2-3 days.
- Trading is discretionary and threshold-based (only act on strong setups), not automatic every cycle.



### 4) Tax-aware and low-turnover preference

- Prefer fewer, higher-conviction trades.
- Use minimum hold-time and turnover caps where possible.
- Keep records for lots, entry/exit rationale, and realized gain/loss for review.



### 5) Backtesting and scenario analysis are required

- Compare multiple algorithms, scenarios, and portfolio constructions before changing live behavior.
- Keep research reproducible and decision outputs versioned.



## Current Phase: TradingView-first Workflow

1. Run research and scoring locally.
2. Produce a decision memo every 2-3 days:
  - ranked tickers/watchlist
  - suggested position sizing
  - risk notes and invalidation levels
  - hold/trim/add/exit recommendation
3. Execute manually in TradingView paper mode.
4. Log outcomes and refine strategy parameters.



## Switching Later

Switching platforms is expected and supported by design.
Only the execution adapter should change; core signal and risk code should remain stable.

## Existing CLI

The current CLI includes `swing-ibkr status` for IBKR connectivity checks. IBKR is not the primary first execution path for this phase, but remains available as an optional future adapter.

It also includes `swing-ibkr memo` to generate a dated markdown decision memo for your 2-3 day review cycle.

Example:

```bash
swing-ibkr memo --watchlist "SPY,QQQ,AAPL,MSFT,NVDA" --cadence-days 3 --monthly-budget 200
```

For real-price, lightweight agentic scoring, use:

```bash
swing-ibkr research --watchlist "SPY,QQQ,AAPL,MSFT,NVDA" --cadence-days 3 --monthly-budget 200
```

This command fetches market prices via `yfinance`, runs a small multi-agent pipeline (technical, momentum, risk, portfolio-manager), and writes an auto-filled action sheet memo.

## Autoresearch (periodic AI harness)

Inspired by [karpathy/autoresearch](https://github.com/karpathy/autoresearch): a **fixed evaluation harness** plus **one agent-editable file** (`autoresearch/strategy.py`) that you improve over time with Cursor/Codex.

### How it maps to karpathy/autoresearch


| karpathy/autoresearch                               | This repo                                              |
| --------------------------------------------------- | ------------------------------------------------------ |
| `program.md` — human-written agent instructions     | `[autoresearch/program.md](autoresearch/program.md)`   |
| `prepare.py` — fixed data + runtime (do not modify) | `[autoresearch/prepare.py](autoresearch/prepare.py)`   |
| `train.py` — **only file the agent edits**          | `[autoresearch/strategy.py](autoresearch/strategy.py)` |
| Fixed budget + `val_bpb` metric                     | Walk-forward backtest + `risk_adjusted_alpha`          |
| Agent loop: edit → train → keep/discard             | Agent loop: edit → `run` → **KEEP/DISCARD**            |




### The loop

1. **Human** maintains `[autoresearch/program.md](autoresearch/program.md)` (research goals, guardrails, prompt).
2. **Agent** edits **only** `[autoresearch/strategy.py](autoresearch/strategy.py)` (weights, thresholds, stops).
3. **Harness** runs a comparable walk-forward backtest (`[autoresearch/evaluate.py](autoresearch/evaluate.py)`) vs `CSPX.L`.
4. `run_experiment.py` logs to `autoresearch/experiments/` and updates `champion.json` if the primary metric improves.

Primary metric (higher is better):

```text
risk_adjusted_alpha = alpha_annualized - 0.35 * |max_drawdown|
```



### Quick start

```bash
cd /Users/uzzielperez/Desktop/swing-trader-ibkr
source .venv/bin/activate
pip install -e .

# One-time / periodic data cache
swing-ibkr autoresearch prepare

# Score current strategy.py (no champion update)
swing-ibkr autoresearch evaluate

# Full cycle: evaluate + KEEP or DISCARD vs champion
swing-ibkr autoresearch run
```



### Run with an AI agent (Cursor / Codex)

Open the repo, point the agent at `[autoresearch/program.md](autoresearch/program.md)`, and prompt:

```text
Read autoresearch/program.md. Run swing-ibkr autoresearch run.
If DISCARD, revert strategy.py and try a small hypothesis-driven change.
Only edit autoresearch/strategy.py. Repeat for 5 cycles and summarize the champion.
```

Artifacts:

```text
autoresearch/
  program.md          # AI harness (human edits)
  prepare.py          # fixed protocol + data cache
  strategy.py         # agent edits
  evaluate.py         # fixed backtest
  run_experiment.py   # one cycle + KEEP/DISCARD
  experiments/
    champion.json     # best run
    log.jsonl         # append-only log
```



### Periodic schedule (suggested)

- **Weekly:** `./run-pipeline.sh` or `REFRESH_DATA=1 ./run-pipeline.sh` after long gaps
- **Daily (if paper trial active):** `swing-ibkr paper-trial run` — included in the full pipeline when `reports/paper-trial-state.json` exists
- **Monthly:** review `experiments/log.jsonl`, decide whether to promote champion into `src/swing_trader_ibkr/research.py`
- **After promotion:** `./run-pipeline.sh` (or individual `research` + gen commands)

Autoresearch tunes the **tactical signal** (10% opportunistic sleeve). The 70/20/10 DCA architecture on the site is unchanged unless you manually promote weights.

## Paper trial (20-day forward test)

The backtest replays history. **Paper trial** runs the **same rules forward** for ~20 calendar days and journals virtual trades in `reports/paper-trial-state.json`.

This uses the autoresearch watchlist + `strategy.py` scoring (conviction ≥ 72, max 3 picks, 20-day hold, 7% stop). Budget default **€20** ≈ 10% of a €200/month plan.

Each pick records **why it ranked**: agent breakdown (technical / momentum / risk), threshold logic, and news theme from `autoresearch/watchlist.json`. Use `pick_notes` in `paper-trial signal`, `journal` + `latest_cycle` in `paper-trial report`, and `rationale` on each open position in `reports/paper-trial-state.json`.

Published on Surge: **Paper Trial Journal** slide (`data/paper-trial.json` via `swing-ibkr-gen-paper-trial`).

```bash
# Start trial (ends ~2026-07-23 if run today)
swing-ibkr paper-trial init --days 20 --budget 20

# What would we buy today? (scores only)
swing-ibkr paper-trial signal

# Run daily or every ~5 days: check stops, exit expired holds, rebalance if due
swing-ibkr paper-trial run

# Sleeve return vs CSPX.L so far (alpha vs 3% target)
swing-ibkr paper-trial report
```

**IBKR paper (optional):** `swing-ibkr status` and `swing-ibkr paper-trial ibkr` compare the journal to your IBKR paper account (TWS/Gateway on port **7497**). Order placement is still **read-only** (`IBKR_READONLY=1`); mirror picks manually in TWS paper or TradingView until you use Alpaca execute below.

Typical 20-day workflow: `init` once → `run` every ~5 trading days (or via `./run-pipeline.sh`) → `report` at end → compare to backtest on the Surge **Autoresearch Lab** slide.

## News-driven watchlist (AI, quantum, healthcare, energy)

The watchlist is **not** auto-discovered from the whole market. You curate **theme seeds** in `[config/news_themes.json](config/news_themes.json)`; the scanner pulls **Yahoo Finance news** for those seeds and ranks tickers by keyword hits + sentiment.

```bash
# Scan themes (pharma/FDA/study, AI, quantum, energy headlines)
swing-ibkr news scan

# Write ranked list → autoresearch/watchlist.json (prepare.py loads this automatically)
swing-ibkr news apply

# US-only symbols for Alpaca paper
swing-ibkr news apply --alpaca-only
```

Edit `config/news_themes.json` to add seeds (e.g. `LLY`, `RGTI`) or keywords (`"phase 3"`, `"quantum"`). Re-run `news apply` before `autoresearch prepare` / `gen-autoresearch`.

## Alpaca paper (opportunistic sleeve)

One-time setup (repo root):

```bash
cp .env.example .env
# Edit .env — paste **paper** keys from https://app.alpaca.markets → Paper → API
```

Required in `.env`:

```text
APCA_API_KEY_ID=PK...
APCA_API_SECRET_KEY=...
APCA_API_BASE_URL=https://paper-api.alpaca.markets
```

Verify keys load:

```bash
swing-ibkr alpaca status
```

If you see `Missing Alpaca keys`, the values in `.env` are still empty — not a cwd issue.

```bash
swing-ibkr paper-trial signal                         # autoresearch picks today
swing-ibkr alpaca execute --budget 20                 # dry-run market orders (US symbols)
swing-ibkr alpaca execute --budget 20 --execute       # submit to Alpaca paper
```

**Note:** Alpaca trades **US tickers** only (`NVDA`, `IONQ`, `JNJ`, …). LSE symbols (`EQQQ.L`, `XDWT.L`) stay in Yahoo backtests; use US proxies (`QQQ`, `SMH`) in `news_themes.json` if you want them on Alpaca.

TradingAgents also has multi-sleeve Alpaca tooling (`alpaca_sleeve_manager.py`) — this repo’s `swing-ibkr alpaca` wires **autoresearch picks** directly.

## MCP Server (for Cursor / Claude Code / Codex in VS Code)

This project now includes an MCP server so your LLM client can call tools directly for prices + recommendation context.

Start server:

```bash
cd /Users/uzzielperez/Desktop/swing-trader-ibkr
source .venv/bin/activate
pip install -e .
swing-ibkr-mcp
```

Available MCP tools:

- `fetch_latest_prices(watchlist_csv, lookback_days)`
- `build_recommendation_context(watchlist_csv, cadence_days, monthly_budget, max_new_positions, min_hold_days, score_threshold)`

Recommended LLM workflow:

1. Call `build_recommendation_context`.
2. Pass returned `score_rows` + `llm_prompt` to Claude/Codex.
3. Execute manually in TradingView after reviewing risk notes.

## License

This project is licensed under the **[GNU Affero General Public License v3.0](https://www.gnu.org/licenses/agpl-3.0.html)** (AGPL-3.0).

You may use, study, modify, and redistribute this software under the terms of AGPL-3.0. If you run a **modified** version as a network service (for example, a hosted API or dashboard built on this code), you must offer corresponding **source code** to users who interact with it over the network.

`SPDX-License-Identifier: AGPL-3.0-or-later`

Full license text: [https://www.gnu.org/licenses/agpl-3.0.txt](https://www.gnu.org/licenses/agpl-3.0.txt)

