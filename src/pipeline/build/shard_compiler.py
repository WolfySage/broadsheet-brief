"""
src/pipeline/build/shard_compiler.py

Stage 4A (v2.3): Compiles verified StoryCards into per-language static JSON shards
and emits dist/data/meta.json with finalized sections, dynamic In Focus events,
language-scoped source metadata, and the tone-matched daily quote.

Run from project root: python -m src.pipeline.build.shard_compiler
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv

from src.pipeline.schemas import LanguageShard, StoryCard

PROJECT_ROOT = Path(__file__).resolve().parents[3]
LANG_CONFIG_PATH = PROJECT_ROOT / "config" / "languages.yaml"
SOURCES_CONFIG_PATH = PROJECT_ROOT / "config" / "sources.yaml"
QUOTES_PATH = PROJECT_ROOT / "config" / "quotes_bank.json"
DATA_DIR = PROJECT_ROOT / "data"
DIST_DATA_DIR = PROJECT_ROOT / "dist" / "data"

BROADSHEET_SECTIONS = [
    {"id": "all", "label": "All"},
    {"id": "national", "label": "National"},
    {"id": "international", "label": "International"},
    {"id": "war_peace", "label": "War & Peace"},
    {"id": "environment_climate", "label": "Environment & Climate"},
    {"id": "sports", "label": "Sports"},
    {"id": "entertainment", "label": "Entertainment"},
    {"id": "sci_tech", "label": "Science & Tech"},
    {"id": "culture", "label": "Culture"},
    {"id": "misc", "label": "Misc"},
    {"id": "weekly_editorial", "label": "Weekly Editorial"},
]


def _collect_source_metadata(
    sources_cfg: dict,
) -> tuple[dict[str, str], list[str], dict[str, str], dict[str, str]]:
    """Return (labels, curated_defaults, categories, languages)."""
    labels: dict[str, str] = {}
    curated_defaults: list[str] = []
    categories: dict[str, str] = {}
    languages: dict[str, str] = {}

    for feed in sources_cfg.get("direct_feeds", []):
        sid = feed["id"]
        labels[sid] = feed["name"]
        categories[sid] = feed.get("source_category", "General")
        languages[sid] = feed.get("language", "en")
        if feed.get("is_curated_default", True):
            curated_defaults.append(sid)

    wn_queries = (
        sources_cfg.get("aggregator_apis", {})
        .get("world_news_api", {})
        .get("queries", [])
    )
    for q in wn_queries:
        sid = q["id"]
        labels[sid] = q["name"]
        categories[sid] = q.get("source_category", "General & Multi-Desk")
        languages[sid] = q.get("language", "en")
        curated_defaults.append(sid)

    return labels, curated_defaults, categories, languages


def _pick_daily_quotes(
    now: datetime,
    top_headlines_by_lang: dict[str, list[str]],
) -> dict[str, dict]:
    """Generate a fresh, non-partisan, tone-matched daily quote via Gemini (or fallback bank)."""
    load_dotenv(PROJECT_ROOT / ".env")
    api_key = os.getenv("LLM_API_KEY", "").strip()
    model = os.getenv("LLM_MODEL", "gemini-3.8-flash").strip()

    bank = json.loads(QUOTES_PATH.read_text(encoding="utf-8")) if QUOTES_PATH.exists() else {}
    day_index = now.timetuple().tm_yday
    picked: dict[str, dict] = {}

    for lang, headlines in top_headlines_by_lang.items():
        if api_key and headlines:
            try:
                lang_label = "Hindi" if lang == "hi" else "English"
                prompt = (
                    f"Based on today's top {lang_label} headlines below, pick ONE famous, real, "
                    f"non-partisan quote (witty, dry-humored, or reflective to match the mood of the day) "
                    f"in {lang_label}. Return ONLY JSON: {{\"text\": \"...\", \"author\": \"...\"}}.\n\n"
                    + "\n".join(f"- {h}" for h in headlines[:4])
                )
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                resp = requests.post(
                    url,
                    params={"key": api_key},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "temperature": 0.7,
                            "responseMimeType": "application/json",
                        },
                    },
                    timeout=15,
                )
                resp.raise_for_status()
                q = json.loads(resp.json()["candidates"][0]["content"]["parts"][0]["text"])
                if q.get("text") and q.get("author"):
                    picked[lang] = {"text": q["text"].strip(), "author": q["author"].strip()}
                    continue
            except Exception as exc:
                print(f"  [quote] Falling back to static bank for {lang}: {exc}")

        items = bank.get(lang, [])
        if items:
            picked[lang] = items[day_index % len(items)]
    return picked


def main() -> None:
    with LANG_CONFIG_PATH.open("r", encoding="utf-8") as f:
        lang_cfg = yaml.safe_load(f)
    with SOURCES_CONFIG_PATH.open("r", encoding="utf-8") as f:
        sources_cfg = yaml.safe_load(f)

    DIST_DATA_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    enabled_languages: list[dict] = []
    in_focus_by_lang: dict[str, list[dict]] = {}
    top_headlines_by_lang: dict[str, list[str]] = {}

    for lang_code, meta in lang_cfg.get("languages", {}).items():
        if not meta.get("enabled", False):
            continue

        in_path = DATA_DIR / f"verified_cards_{lang_code}.json"
        if not in_path.exists():
            print(f"  [{lang_code}] Skipping — {in_path.name} not found.")
            continue

        with in_path.open("r", encoding="utf-8") as f:
            raw_cards = json.load(f)

        stories = [StoryCard.model_validate(card) for card in raw_cards]
        top_headlines_by_lang[lang_code] = [s.headline for s in stories[:4]]

        shard = LanguageShard(
            language=lang_code,
            direction=meta.get("direction", "ltr"),
            generated_at=now,
            story_count=len(stories),
            stories=stories,
        )

        lang_dir = DIST_DATA_DIR / lang_code
        lang_dir.mkdir(parents=True, exist_ok=True)
        out_path = lang_dir / "latest.json"
        out_path.write_text(shard.model_dump_json(indent=2), encoding="utf-8")

        # Dynamic "In Focus" events: auto-promote any story with >= 3 distinct sources
        in_focus_by_lang[lang_code] = [
            {
                "event_id": s.event_id,
                "headline": s.headline,
                "section": s.section,
                "source_count": len(s.sources),
            }
            for s in stories
            if len(s.sources) >= 3
        ][:3]

        enabled_languages.append(
            {
                "code": lang_code,
                "name": meta["name"],
                "native_name": meta.get("native_name", meta["name"]),
                "direction": meta.get("direction", "ltr"),
                "fallback_notice": meta.get("fallback_notice", ""),
                "story_count": len(stories),
            }
        )
        print(
            f"  [{lang_code}] Compiled {len(stories)} stories "
            f"(In Focus: {len(in_focus_by_lang[lang_code])}) -> "
            f"{out_path.relative_to(PROJECT_ROOT)}"
        )

    labels, curated_defaults, categories, languages = _collect_source_metadata(sources_cfg)
    meta_payload = {
        "generated_at": now.isoformat(),
        "default_language": lang_cfg.get("default_language", "en"),
        "sections": BROADSHEET_SECTIONS,
        "in_focus": in_focus_by_lang,
        "daily_quotes": _pick_daily_quotes(now, top_headlines_by_lang),
        "languages": enabled_languages,
        "default_source_priority": sources_cfg.get("default_source_priority", []),
        "curated_default_sources": curated_defaults,
        "source_labels": labels,
        "source_categories": categories,
        "source_languages": languages,
    }

    meta_path = DIST_DATA_DIR / "meta.json"
    meta_path.write_text(
        json.dumps(meta_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"  [meta] Wrote {meta_path.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()