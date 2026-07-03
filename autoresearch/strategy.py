"""Agent-editable strategy surface — the ONLY file the AI harness should modify.

Tune scoring weights, thresholds, and position rules here, then run:
  python autoresearch/run_experiment.py

Inspired by karpathy/autoresearch ``train.py`` (single mutable experiment file).
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from swing_trader_ibkr.research import _close_series, _rsi

# --- blend weights (conviction = weighted sum of agent scores) ---

TECH_WEIGHT = 0.40
MOM_WEIGHT = 0.35
RISK_WEIGHT = 0.25

# --- portfolio rules ---

SCORE_THRESHOLD = 72  # min conviction to take a position
MAX_POSITIONS = 3
STOP_PCT = 0.07  # exit if close falls this far below entry

# --- technical agent knobs ---

TECH_BASE = 50
TECH_ABOVE_MA20 = 20
TECH_BELOW_MA20 = -15
TECH_MA20_ABOVE_MA50 = 20
TECH_MA20_BELOW_MA50 = -15
TECH_RSI_OVERSOLD = 10  # RSI < 35
TECH_RSI_OVERBOUGHT = -10  # RSI > 70
RSI_OVERSOLD_LEVEL = 35
RSI_OVERBOUGHT_LEVEL = 70

# --- momentum agent knobs ---

MOM_BASE = 50
MOM_RET30_STRONG = 0.05
MOM_RET30_WEAK = -0.05
MOM_RET30_STRONG_SCORE = 25
MOM_RET30_WEAK_SCORE = -20
MOM_RET10_STRONG = 0.02
MOM_RET10_WEAK = -0.02
MOM_RET10_STRONG_SCORE = 15
MOM_RET10_WEAK_SCORE = -10

# --- risk agent knobs ---

RISK_BASE = 70
RISK_VOL_HIGH = 0.45
RISK_VOL_MED = 0.30
RISK_VOL_HIGH_PENALTY = -30
RISK_VOL_MED_PENALTY = -15
RISK_DD_DEEP = -0.20
RISK_DD_MED = -0.10
RISK_DD_DEEP_PENALTY = -25
RISK_DD_MED_PENALTY = -10


def _clip(score: int) -> int:
    return max(0, min(100, score))


def technical_score(df: pd.DataFrame) -> tuple[int, dict[str, Any]]:
    close = _close_series(df)
    ma20 = float(close.rolling(20).mean().iloc[-1])
    ma50 = float(close.rolling(50).mean().iloc[-1])
    last = float(close.iloc[-1])
    rsi14 = float(_rsi(close, 14).iloc[-1])

    score = TECH_BASE
    score += TECH_ABOVE_MA20 if last > ma20 else TECH_BELOW_MA20
    score += TECH_MA20_ABOVE_MA50 if ma20 > ma50 else TECH_MA20_BELOW_MA50
    if rsi14 < RSI_OVERSOLD_LEVEL:
        score += TECH_RSI_OVERSOLD
    elif rsi14 > RSI_OVERBOUGHT_LEVEL:
        score += TECH_RSI_OVERBOUGHT

    return _clip(score), {"ma20": ma20, "ma50": ma50, "rsi14": rsi14, "close": last}


def momentum_score(df: pd.DataFrame) -> tuple[int, dict[str, Any]]:
    close = _close_series(df)
    ret_10 = float(close.iloc[-1] / close.iloc[-11] - 1) if len(close) > 11 else 0.0
    ret_30 = float(close.iloc[-1] / close.iloc[-31] - 1) if len(close) > 31 else 0.0

    score = MOM_BASE
    if ret_30 > MOM_RET30_STRONG:
        score += MOM_RET30_STRONG_SCORE
    elif ret_30 < MOM_RET30_WEAK:
        score += MOM_RET30_WEAK_SCORE
    if ret_10 > MOM_RET10_STRONG:
        score += MOM_RET10_STRONG_SCORE
    elif ret_10 < MOM_RET10_WEAK:
        score += MOM_RET10_WEAK_SCORE

    return _clip(score), {"ret10": ret_10, "ret30": ret_30}


def risk_score(df: pd.DataFrame) -> tuple[int, dict[str, Any]]:
    close = _close_series(df)
    rets = close.pct_change().dropna()
    vol20 = float(rets.tail(20).std() * (252**0.5)) if not rets.empty else 0.0
    drawdown = float(close.iloc[-1] / close.cummax().iloc[-1] - 1)

    score = RISK_BASE
    if vol20 > RISK_VOL_HIGH:
        score += RISK_VOL_HIGH_PENALTY
    elif vol20 > RISK_VOL_MED:
        score += RISK_VOL_MED_PENALTY
    if drawdown < RISK_DD_DEEP:
        score += RISK_DD_DEEP_PENALTY
    elif drawdown < RISK_DD_MED:
        score += RISK_DD_MED_PENALTY

    return _clip(score), {"vol20": vol20, "drawdown": drawdown}


def conviction(df: pd.DataFrame) -> tuple[int, dict[str, Any]]:
    tech, tech_ctx = technical_score(df)
    mom, mom_ctx = momentum_score(df)
    risk, risk_ctx = risk_score(df)
    conv = int(round(TECH_WEIGHT * tech + MOM_WEIGHT * mom + RISK_WEIGHT * risk))
    return conv, {"tech": tech, "mom": mom, "risk": risk, "ctx": {"tech": tech_ctx, "mom": mom_ctx, "risk": risk_ctx}}


def select_positions(
    scores: list[tuple[str, int]],
    *,
    threshold: int = SCORE_THRESHOLD,
    max_positions: int = MAX_POSITIONS,
) -> list[str]:
    eligible = [(t, c) for t, c in scores if c >= threshold]
    eligible.sort(key=lambda x: x[1], reverse=True)
    return [t for t, _ in eligible[:max_positions]]
