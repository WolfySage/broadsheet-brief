"""
src/pipeline/ingest/world_news.py

Fetches full-text regional Indian and international articles from World News API
using the queries defined in config/sources.yaml.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import requests


def _extract_domain(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def fetch_world_news(sources_cfg: dict, lookback_hours: int = 24) -> list[dict]:
    """Query World News API for all enabled queries; skip gracefully if no API key."""
    api_key = os.getenv("WORLD_NEWS_API_KEY", "").strip()
    if not api_key:
        print("[world_news] WORLD_NEWS_API_KEY not set in .env — skipping API pull.")
        return []

    wn_cfg = sources_cfg.get("aggregator_apis", {}).get("world_news_api", {})
    endpoint = wn_cfg.get("endpoint", "https://api.worldnewsapi.com/search-news")
    excluded = {d.lower() for d in sources_cfg.get("excluded_domains", [])}

    now = datetime.now(timezone.utc)
    earliest = (now - timedelta(hours=lookback_hours)).strftime("%Y-%m-%d %H:%M:%S")
    latest = now.strftime("%Y-%m-%d %H:%M:%S")

    headers = {"x-api-key": api_key}
    articles: list[dict] = []

    for q in wn_cfg.get("queries", []):
        if not q.get("enabled", False):
            continue

        params: dict[str, str | int] = {
            "language": q["language"],
            "number": q.get("number", 15),
            "earliest-publish-date": earliest,
            "latest-publish-date": latest,
            "sort": "publish-time",
            "sort-direction": "DESC",
        }
        if "source_country" in q:
            params["source-country"] = q["source_country"]
        if "location_filter" in q:
            params["location-filter"] = q["location_filter"]

        resp = requests.get(endpoint, headers=headers, params=params, timeout=20)
        if resp.status_code == 402:
            print("[world_news] Daily free-tier point limit reached (HTTP 402). Stopping.")
            break
        resp.raise_for_status()

        for item in resp.json().get("news", []):
            url = item.get("url", "").strip()
            if not url or _extract_domain(url) in excluded:
                continue

            articles.append(
                {
                    "source_id": q["id"],
                    "source_name": q["name"],
                    "language": item.get("language", q["language"]),
                    "region": item.get("source_country", "in"),
                    "title": item.get("title", "").strip(),
                    "url": url,
                    "published_at": item.get("publish_date", now.isoformat()),
                    "text": (item.get("text") or item.get("summary") or "").strip(),
                    "full_text": True,
                }
            )

    return articles