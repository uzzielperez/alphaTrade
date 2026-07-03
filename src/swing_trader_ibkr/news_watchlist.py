"""Theme-based news scanner → ranked opportunistic watchlist.

Uses Yahoo Finance news on theme seed tickers (no random market scan).
Human curates seeds/keywords in config/news_themes.json.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import yfinance as yf

_POSITIVE = {
    "beat", "beats", "strong", "surge", "rally", "up", "growth", "upgrade",
    "record", "bullish", "profit", "approval", "approved", "breakthrough",
}
_NEGATIVE = {
    "miss", "misses", "weak", "drop", "down", "fall", "cut", "downgrade",
    "lawsuit", "probe", "bearish", "loss", "delay", "failed", "reject",
}


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def _themes_config_path() -> Path:
    return _repo_root() / "config" / "news_themes.json"


def _generated_watchlist_path() -> Path:
    return _repo_root() / "autoresearch" / "watchlist.json"


def _load_themes_config(path: Path | None = None) -> dict[str, Any]:
    p = path or _themes_config_path()
    return json.loads(p.read_text(encoding="utf-8"))


def _extract_news_item(raw: dict) -> dict[str, str]:
    if "content" in raw:
        c = raw.get("content") or {}
        title = c.get("title", "")
        summary = c.get("summary", "")
        provider = (c.get("provider") or {}).get("displayName", "Unknown")
        url_obj = c.get("canonicalUrl") or c.get("clickThroughUrl") or {}
        link = url_obj.get("url", "")
        pub_date = c.get("pubDate", "")
    else:
        title = raw.get("title", "")
        summary = raw.get("summary", "")
        provider = raw.get("publisher", "Unknown")
        link = raw.get("link", "")
        pub_date = str(raw.get("providerPublishTime", ""))
    return {
        "title": title,
        "summary": summary,
        "provider": provider,
        "link": link,
        "published_at": pub_date,
    }


def _parse_pub_date(pub: str, cutoff: datetime) -> bool:
    if not pub:
        return True
    try:
        dt = datetime.fromisoformat(pub.replace("Z", "+00:00"))
        return dt.replace(tzinfo=None) >= cutoff
    except Exception:
        return True


def _sentiment_score(text: str) -> int:
    t = text.lower()
    score = 0
    for tok in _POSITIVE:
        if tok in t:
            score += 1
    for tok in _NEGATIVE:
        if tok in t:
            score -= 1
    return score


def _keyword_hits(text: str, keywords: list[str]) -> int:
    t = f" {text.lower()} "
    return sum(1 for kw in keywords if kw.lower() in t or kw.lower() in text.lower())


def _alpaca_symbol(ticker: str) -> str | None:
    """Alpaca US equities: strip exchange suffix (.L, .DE, etc.)."""
    base = ticker.split(".")[0].upper()
    if not re.fullmatch(r"[A-Z]{1,5}", base):
        return None
    return base


@dataclass
class TickerNewsScore:
    ticker: str
    theme: str
    theme_label: str
    headline_count: int
    keyword_hits: int
    sentiment_score: int
    composite_score: float
    alpaca_symbol: str | None
    sample_headlines: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ticker": self.ticker,
            "theme": self.theme,
            "theme_label": self.theme_label,
            "headline_count": self.headline_count,
            "keyword_hits": self.keyword_hits,
            "sentiment_score": self.sentiment_score,
            "composite_score": round(self.composite_score, 2),
            "alpaca_symbol": self.alpaca_symbol,
            "sample_headlines": self.sample_headlines,
        }


def scan_theme_news(
    *,
    config_path: Path | None = None,
    alpaca_only: bool = False,
) -> dict[str, Any]:
    cfg = _load_themes_config(config_path)
    lookback = int(cfg.get("lookback_days", 7))
    per_seed = int(cfg.get("headlines_per_seed", 12))
    cutoff = datetime.utcnow() - timedelta(days=lookback)
    themes: dict[str, Any] = cfg.get("themes", {})

    all_scores: list[TickerNewsScore] = []
    theme_summaries: dict[str, Any] = {}

    for theme_id, theme in themes.items():
        keywords = theme.get("keywords", [])
        seeds = theme.get("seeds", [])
        label = theme.get("label", theme_id)
        theme_rows: list[TickerNewsScore] = []

        for ticker in seeds:
            try:
                raw_news = yf.Ticker(ticker).get_news(count=per_seed * 2) or []
            except Exception as exc:
                theme_rows.append(
                    TickerNewsScore(
                        ticker=ticker,
                        theme=theme_id,
                        theme_label=label,
                        headline_count=0,
                        keyword_hits=0,
                        sentiment_score=0,
                        composite_score=0.0,
                        alpaca_symbol=_alpaca_symbol(ticker),
                        sample_headlines=[{"error": str(exc)}],
                    )
                )
                continue

            hits = 0
            sentiment = 0
            samples: list[dict[str, Any]] = []
            count = 0
            for item in raw_news:
                n = _extract_news_item(item)
                if not _parse_pub_date(n.get("published_at", ""), cutoff):
                    continue
                text = f"{n.get('title', '')} {n.get('summary', '')}"
                kh = _keyword_hits(text, keywords)
                ss = _sentiment_score(text)
                hits += kh
                sentiment += ss
                count += 1
                if len(samples) < 3:
                    samples.append(
                        {
                            "title": n.get("title", ""),
                            "provider": n.get("provider", ""),
                            "published_at": n.get("published_at", ""),
                            "keyword_hits": kh,
                            "sentiment": ss,
                            "link": n.get("link", ""),
                        }
                    )
                if count >= per_seed:
                    break

            composite = count * 1.5 + hits * 3.0 + sentiment * 2.0
            row = TickerNewsScore(
                ticker=ticker,
                theme=theme_id,
                theme_label=label,
                headline_count=count,
                keyword_hits=hits,
                sentiment_score=sentiment,
                composite_score=composite,
                alpaca_symbol=_alpaca_symbol(ticker),
                sample_headlines=samples,
            )
            theme_rows.append(row)

        theme_rows.sort(key=lambda r: r.composite_score, reverse=True)
        all_scores.extend(theme_rows)
        theme_summaries[theme_id] = {
            "label": label,
            "top": [r.to_dict() for r in theme_rows[:3]],
            "total_headlines": sum(r.headline_count for r in theme_rows),
        }

    max_wl = int(cfg.get("max_watchlist", 8))
    min_per = int(cfg.get("min_per_theme", 1))

    picked: list[str] = []
    picked_set: set[str] = set()

    for theme_id, theme in themes.items():
        rows = [r for r in all_scores if r.theme == theme_id]
        rows.sort(key=lambda r: r.composite_score, reverse=True)
        n = 0
        for row in rows:
            if alpaca_only and not row.alpaca_symbol:
                continue
            sym = row.ticker
            if sym in picked_set:
                continue
            if row.composite_score <= 0 and n >= min_per:
                continue
            picked.append(sym)
            picked_set.add(sym)
            n += 1
            if n >= max(2, min_per + 1):
                break

    for row in sorted(all_scores, key=lambda r: r.composite_score, reverse=True):
        if len(picked) >= max_wl:
            break
        if alpaca_only and not row.alpaca_symbol:
            continue
        if row.ticker in picked_set:
            continue
        if row.composite_score <= 0:
            continue
        picked.append(row.ticker)
        picked_set.add(row.ticker)

    return {
        "generated_on": str(date.today()),
        "lookback_days": lookback,
        "alpaca_only": alpaca_only,
        "watchlist": picked,
        "alpaca_symbols": [_alpaca_symbol(t) for t in picked if _alpaca_symbol(t)],
        "theme_summaries": theme_summaries,
        "scores": [r.to_dict() for r in sorted(all_scores, key=lambda r: -r.composite_score)],
        "config_path": str(config_path or _themes_config_path()),
    }


def apply_watchlist(
    scan: dict[str, Any] | None = None,
    *,
    alpaca_only: bool = False,
    output_path: Path | None = None,
) -> Path:
    payload = scan or scan_theme_news(alpaca_only=alpaca_only)
    out = output_path or _generated_watchlist_path()
    out.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "generated_on": payload["generated_on"],
        "source": "news_theme_scan",
        "lookback_days": payload["lookback_days"],
        "alpaca_only": alpaca_only,
        "watchlist": payload["watchlist"],
        "alpaca_symbols": payload.get("alpaca_symbols", []),
        "theme_summaries": payload.get("theme_summaries", {}),
    }
    out.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return out


def load_generated_watchlist() -> list[str] | None:
    path = _generated_watchlist_path()
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    wl = data.get("watchlist")
    return list(wl) if wl else None
