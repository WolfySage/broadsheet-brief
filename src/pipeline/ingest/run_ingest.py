"""
src/pipeline/ingest/run_ingest.py

CLI entry point for Stage 1 ingestion.
Run from project root: python -m src.pipeline.ingest.run_ingest
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import yaml
from dotenv import load_dotenv

from src.pipeline.ingest.rss_feeds import fetch_rss_feeds
from src.pipeline.ingest.world_news import fetch_world_news

PROJECT_ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = PROJECT_ROOT / "config" / "sources.yaml"
RAW_DIR = PROJECT_ROOT / "data" / "raw"


def main() -> None:
    load_dotenv(PROJECT_ROOT / ".env")
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        sources_cfg = yaml.safe_load(f)

    rss_articles = fetch_rss_feeds(sources_cfg)
    api_articles = fetch_world_news(sources_cfg)

    # Deduplicate by canonical URL
    seen_urls: set[str] = set()
    merged: list[dict] = []
    for article in rss_articles + api_articles:
        if article["url"] not in seen_urls:
            seen_urls.add(article["url"])
            merged.append(article)

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_path = RAW_DIR / f"snapshot_{ts}.json"

    with out_path.open("w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)

    by_lang = Counter(a["language"] for a in merged)
    by_source = Counter(a["source_id"] for a in merged)

    print(f"\nSaved {len(merged)} unique articles -> {out_path.relative_to(PROJECT_ROOT)}")
    print(f"By language: {dict(by_lang)}")
    print(f"By source:   {dict(by_source)}")


if __name__ == "__main__":
    main()