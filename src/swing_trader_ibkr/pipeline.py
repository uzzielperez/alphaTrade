"""Run the full research → site publish pipeline."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Run full swing-trader-ibkr pipeline")
    p.add_argument(
        "--domain",
        default="portfolio-growth-lab.surge.sh",
        help="Surge domain (default: stable portfolio-growth-lab.surge.sh)",
    )
    p.add_argument("--refresh-data", action="store_true", help="Re-download Yahoo history")
    p.add_argument("--skip-news", action="store_true", help="Skip news watchlist apply")
    p.add_argument("--skip-deploy", action="store_true", help="Skip Surge deploy")
    p.add_argument("--alpaca-news", action="store_true", help="US-only watchlist for Alpaca")
    args = p.parse_args(argv)

    script = _repo_root() / "run-pipeline.sh"
    if not script.is_file():
        print(f"Missing {script}", file=sys.stderr)
        sys.exit(1)

    env = os.environ.copy()
    env["DOMAIN"] = args.domain
    env["REFRESH_DATA"] = "1" if args.refresh_data else "0"
    env["SKIP_NEWS"] = "1" if args.skip_news else "0"
    env["SKIP_DEPLOY"] = "1" if args.skip_deploy else "0"
    env["ALPACA_NEWS"] = "1" if args.alpaca_news else "0"

    proc = subprocess.run(["bash", str(script)], env=env)
    sys.exit(proc.returncode)


if __name__ == "__main__":
    main()
