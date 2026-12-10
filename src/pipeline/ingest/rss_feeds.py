"""
src/pipeline/ingest/rss_feeds.py

Fetches enabled direct RSS/Atom feeds defined in config/sources.yaml,
applies editorial URL blocks, and extracts public-domain images where cleared.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from time import mktime
from urllib.parse import urlparse

import feedparser
import requests
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[3]
OVERRIDES_PATH = PROJECT_ROOT / "config" / "editorial_overrides.yaml"
USER_AGENT = "NewsDiffEngine/2.1 (+https://github.com/wolfysage)"
IMG_SRC_RE = re.compile(r'<img[^>]+src=["\'](https?://[^"\']+)["\']', re.IGNORECASE)


def _extract_domain(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def _parse_published(entry: dict) -> str:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed:
        dt = datetime.fromtimestamp(mktime(parsed), tz=timezone.utc)
        return dt.isoformat()
    return datetime.now(timezone.utc).isoformat()


def _extract_image_url(entry: dict, raw_html: str = "") -> str | None:
    """Pull cleared image URL from RSS enclosures, media tags, or embedded HTML <img>."""
    for enc in entry.get("enclosures", []):
        href = enc.get("href") or enc.get("url")
        if href and (
            str(enc.get("type", "")).startswith("image/")
            or href.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))
        ):
            return href
    for media in entry.get("media_content", []) + entry.get("media_thumbnail", []):
        if media.get("url"):
            return media["url"]
    if raw_html:
        match = IMG_SRC_RE.search(raw_html)
        if match:
            return match.group(1)
    return None


def _load_blocked_urls() -> set[str]:
    if not OVERRIDES_PATH.exists():
        return set()
    with OVERRIDES_PATH.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return {u.strip() for u in data.get("block_urls", []) if u}


def fetch_rss_feeds(sources_cfg: dict, max_per_feed: int = 12) -> list[dict]:
    """Poll all enabled type=='rss' feeds and drop any blocked URLs/domains."""
    excluded_domains = {d.lower() for d in sources_cfg.get("excluded_domains", [])}
    blocked_urls = _load_blocked_urls()
    articles: list[dict] = []

    for feed_cfg in sources_cfg.get("direct_feeds", []):
        if not feed_cfg.get("enabled", False) or feed_cfg.get("type") != "rss":
            continue

        try:
            resp = requests.get(
                feed_cfg["url"],
                headers={"User-Agent": USER_AGENT},
                timeout=12,
            )
            resp.raise_for_status()
            parsed = feedparser.parse(resp.content)
        except Exception as exc:
            print(f"[rss] Skipped {feed_cfg['id']} ({exc})")
            continue

        allow_images = bool(feed_cfg.get("allow_images", False))

        for entry in parsed.entries[:max_per_feed]:
            link = entry.get("link", "").strip()
            if not link or link in blocked_urls or _extract_domain(link) in excluded_domains:
                continue

            raw_text = ""
            if "content" in entry and entry.content:
                raw_text = entry.content[0].get("value", "")
            if not raw_text:
                raw_text = entry.get("summary", "") or entry.get("description", "")

            articles.append(
                {
                    "source_id": feed_cfg["id"],
                    "source_name": feed_cfg["name"],
                    "language": feed_cfg["language"],
                    "region": feed_cfg.get("region", "global"),
                    "section": feed_cfg.get("section", "general"),
                    "is_curated_default": bool(feed_cfg.get("is_curated_default", True)),
                    "image_url": _extract_image_url(entry, raw_text) if allow_images else None,
                    "title": entry.get("title", "").strip(),
                    "url": link,
                    "published_at": _parse_published(entry),
                    "text": raw_text.strip(),
                    "full_text": bool(feed_cfg.get("full_text", False)),
                }
            )

    return articles