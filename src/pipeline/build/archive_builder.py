"""
src/pipeline/build/archive_builder.py

Stage 4B: Merges verified StoryCards into rolling monthly archives
(dist/data/{lang}/archive/YYYY-MM.json) and updates the Top-100 keyword index.

Run from project root: python -m src.pipeline.build.archive_builder
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import yaml

from src.pipeline.schemas import (
    ArchiveKeywordEntry,
    MonthlyArchiveShard,
    StoryCard,
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
LANG_CONFIG_PATH = PROJECT_ROOT / "config" / "languages.yaml"
DATA_DIR = PROJECT_ROOT / "data"
DIST_DATA_DIR = PROJECT_ROOT / "dist" / "data"


def _build_top_keywords(
    stories: list[StoryCard],
    limit: int = 100,
) -> list[ArchiveKeywordEntry]:
    """Rank keywords by how many distinct archived events mention them."""
    kw_to_events: dict[str, list[str]] = defaultdict(list)

    for story in stories:
        for kw in story.keywords:
            clean_kw = kw.strip().lower()
            if clean_kw and story.event_id not in kw_to_events[clean_kw]:
                kw_to_events[clean_kw].append(story.event_id)

    ranked = sorted(
        kw_to_events.items(),
        key=lambda item: (-len(item[1]), item[0]),
    )[:limit]

    return [
        ArchiveKeywordEntry(
            keyword=kw,
            mention_count=len(event_ids),
            event_ids=event_ids,
        )
        for kw, event_ids in ranked
    ]


def main() -> None:
    with LANG_CONFIG_PATH.open("r", encoding="utf-8") as f:
        lang_cfg = yaml.safe_load(f)

    now = datetime.now(timezone.utc)
    month_key = now.strftime("%Y-%m")

    for lang_code, meta in lang_cfg.get("languages", {}).items():
        if not meta.get("enabled", False):
            continue

        in_path = DATA_DIR / f"verified_cards_{lang_code}.json"
        if not in_path.exists():
            continue

        with in_path.open("r", encoding="utf-8") as f:
            incoming_cards = [StoryCard.model_validate(c) for c in json.load(f)]

        archive_dir = DIST_DATA_DIR / lang_code / "archive"
        archive_dir.mkdir(parents=True, exist_ok=True)
        archive_path = archive_dir / f"{month_key}.json"

        # Load existing monthly archive if present so runs accumulate cleanly
        merged_by_id: dict[str, StoryCard] = {}
        if archive_path.exists():
            existing = MonthlyArchiveShard.model_validate_json(
                archive_path.read_text(encoding="utf-8")
            )
            for card in existing.archived_stories:
                merged_by_id[card.event_id] = card

        for card in incoming_cards:
            merged_by_id[card.event_id] = card

        all_stories = sorted(
            merged_by_id.values(),
            key=lambda s: s.updated_at,
            reverse=True,
        )

        archive_shard = MonthlyArchiveShard(
            month=month_key,
            language=lang_code,
            generated_at=now,
            top_keywords=_build_top_keywords(all_stories, limit=100),
            archived_stories=all_stories,
        )

        archive_path.write_text(
            archive_shard.model_dump_json(indent=2),
            encoding="utf-8",
        )
        print(
            f"  [{lang_code}] Archive {month_key}: {len(all_stories)} stories, "
            f"{len(archive_shard.top_keywords)} keywords -> "
            f"{archive_path.relative_to(PROJECT_ROOT)}"
        )


if __name__ == "__main__":
    main()