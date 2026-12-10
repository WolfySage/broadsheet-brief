"""
src/pipeline/schemas.py

Deterministic Pydantic v2 data contracts for the Layered Story Card,
Multi-Section Broadsheet Shards, Story Threading, and Rolling Monthly Archives.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


SectionType = Literal[
    "national",
    "international",
    "war_peace",
    "environment_climate",
    "sports",
    "entertainment",
    "sci_tech",
    "culture",
    "misc",
    "weekly_editorial",
    "general",
]

class VerifiedQuote(BaseModel):
    """Exact substring from an ingested article used by the anti-hallucination guardrail."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(..., min_length=1, description="Matches SourceBrief.source_id")
    verbatim_quote: str = Field(
        ...,
        min_length=15,
        max_length=500,
        description="Exact substring verified against raw source text.",
    )
    verified: bool = Field(
        default=False,
        description="Set to True only after guardrail.py confirms exact substring match.",
    )


class ConsensusPoint(BaseModel):
    """A single plain-English fact corroborated across reporting outlets."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=10, max_length=280)
    supporting_source_ids: list[str] = Field(..., min_length=1)
    quotes: list[VerifiedQuote] = Field(..., min_length=1)


class DivergencePoint(BaseModel):
    """Plain-English callout highlighting concrete factual or framing gaps between outlets."""

    model_config = ConfigDict(extra="forbid")

    topic: str = Field(
        ...,
        min_length=3,
        max_length=80,
        description="Short label, e.g. 'Disputed seat count' or 'Timeline status'.",
    )
    description: str = Field(..., min_length=15, max_length=320)
    outlets_involved: list[str] = Field(..., min_length=2)


class TimelineUpdate(BaseModel):
    """Stacked chronological development appended when an existing story evolves."""

    model_config = ConfigDict(extra="forbid")

    timestamp: datetime
    headline: str = Field(..., min_length=8, max_length=200)
    source_name: str = Field(..., min_length=1)
    url: HttpUrl


class SourceBrief(BaseModel):
    """Expandable per-outlet card rendered in the user's custom priority order."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(..., min_length=1)
    source_name: str = Field(..., min_length=1)
    language: str = Field(..., min_length=2, max_length=5, description="ISO 639-1 code")
    article_title: str = Field(..., min_length=5, max_length=300)
    canonical_url: HttpUrl = Field(..., description="Direct link to original publisher article.")
    published_at: datetime
    focus_summary: str = Field(
        ...,
        min_length=15,
        max_length=260,
        description="1-2 sentences on what this specific outlet focused on.",
    )
    unique_detail: str | None = Field(
        default=None,
        max_length=220,
        description="Key verified detail reported primarily by this outlet.",
    )
    is_translated_fallback: bool = Field(
        default=False,
        description="True if synthesized from a different language than the shard.",
    )
    is_curated_default: bool = Field(
        default=True,
        description="True if shown by default; False if user must opt in via Source Priority.",
    )


class SocialPulseItem(BaseModel):
    """Ground report or community thread kept strictly separate from verified news consensus."""

    model_config = ConfigDict(extra="forbid")

    platform: Literal["youtube", "reddit", "google_trends"]
    author_or_channel: str = Field(..., min_length=1)
    title: str = Field(..., min_length=3, max_length=300)
    url: HttpUrl
    published_at: datetime
    excerpt: str = Field(..., min_length=10, max_length=300)


class StoryCard(BaseModel):
    """Core single-column Layered Story Card rendered by the static PWA."""

    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(..., min_length=6, description="Persistent thread/cluster ID.")
    language: str = Field(..., min_length=2, max_length=5, description="Target display language.")
    section: SectionType = Field(default="general")
    sport_tag: str | None = Field(
        default=None,
        description="Sub-sport label (cricket, football, tennis, etc.) for 30% dominance cap.",
    )
    headline: str = Field(..., min_length=10, max_length=180)
    status_flag: Literal[
        "BREAKING",
        "CONFIRMED",
        "DEVELOPING",
        "PENDING_PROCEDURAL_CONFIRMATION",
    ] = "CONFIRMED"
    parent_topic: str | None = Field(
        default=None,
        max_length=80,
        description="Broad entity umbrella or pinned dossier ID.",
    )
    image_url: HttpUrl | None = Field(
        default=None,
        description="Public-domain/CC image URL (e.g., NASA APOD) when legally cleared.",
    )
    keywords: list[str] = Field(default_factory=list, max_length=10)
    consensus_brief: list[ConsensusPoint] = Field(..., min_length=1, max_length=5)
    divergences: list[DivergencePoint] = Field(default_factory=list, max_length=4)
    timeline_updates: list[TimelineUpdate] = Field(default_factory=list, max_length=8)
    sources: list[SourceBrief] = Field(..., min_length=1)
    social_pulse: list[SocialPulseItem] = Field(default_factory=list, max_length=6)
    synthesized_from_fallback: bool = Field(
        default=False,
        description="True when no native-language article existed for this cluster.",
    )
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def validate_source_references(self) -> StoryCard:
        """Fail fast if any consensus bullet or quote cites a source_id not in `sources`."""
        valid_ids = {s.source_id for s in self.sources}

        for point in self.consensus_brief:
            missing_refs = set(point.supporting_source_ids) - valid_ids
            if missing_refs:
                raise ValueError(
                    f"ConsensusPoint references unknown source_ids: {sorted(missing_refs)}"
                )
            for quote in point.quotes:
                if quote.source_id not in valid_ids:
                    raise ValueError(
                        f"VerifiedQuote references unknown source_id: '{quote.source_id}'"
                    )
        return self


class LanguageShard(BaseModel):
    """Compiled payload written to dist/data/{lang}/latest.json."""

    model_config = ConfigDict(extra="forbid")

    language: str
    direction: Literal["ltr", "rtl"] = "ltr"
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    story_count: int = Field(..., ge=0)
    stories: list[StoryCard]


class ArchiveKeywordEntry(BaseModel):
    """Top-100 monthly keyword entry linking to archived event IDs."""

    model_config = ConfigDict(extra="forbid")

    keyword: str
    mention_count: int = Field(..., ge=1)
    event_ids: list[str] = Field(..., min_length=1)


class MonthlyArchiveShard(BaseModel):
    """Compiled rolling monthly payload written to dist/data/{lang}/archive/YYYY-MM.json."""

    model_config = ConfigDict(extra="forbid")

    month: str = Field(..., pattern=r"^\d{4}-\d{2}$", description="Format: YYYY-MM")
    language: str
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    top_keywords: list[ArchiveKeywordEntry] = Field(default_factory=list, max_length=100)
    archived_stories: list[StoryCard] = Field(default_factory=list)