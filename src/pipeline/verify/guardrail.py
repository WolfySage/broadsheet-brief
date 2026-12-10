"""
src/pipeline/verify/guardrail.py

Deterministic anti-hallucination gate.
Every ConsensusPoint must be backed by at least one verbatim substring quote
that actually exists in the raw ingested source text (handles English + Devanagari/Unicode).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from src.pipeline.schemas import ConsensusPoint, StoryCard, VerifiedQuote


@dataclass
class GuardrailReport:
    """Audit log of what the deterministic guardrail kept or dropped."""

    event_id: str
    card_passed: bool
    kept_claims: int = 0
    dropped_claims: int = 0
    dropped_quotes: int = 0
    reasons: list[str] = field(default_factory=list)


def normalize_for_match(text: str) -> str:
    """
    Normalize Unicode (NFKC for Devanagari/multilingual safety), curly quotes,
    dashes, and whitespace so minor punctuation formatting does not cause false rejections.
    """
    normalized = unicodedata.normalize("NFKC", text)
    replacements = {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u00a0": " ",
    }
    for old, new in replacements.items():
        normalized = normalized.replace(old, new)
    normalized = re.sub(r"\s+", " ", normalized).strip().lower()
    return normalized


def verify_story_card(
    card: StoryCard,
    raw_sources: dict[str, str],
) -> tuple[StoryCard | None, GuardrailReport]:
    """
    Verify all quotes in a StoryCard against raw ingested article text.

    - Quotes not found verbatim in their cited source_id are dropped.
    - Any ConsensusPoint left with 0 verified quotes is dropped.
    - If 0 ConsensusPoints survive, the entire StoryCard is rejected (returns None).
    """
    report = GuardrailReport(event_id=card.event_id, card_passed=False)
    normalized_corpus = {
        source_id: normalize_for_match(raw_text)
        for source_id, raw_text in raw_sources.items()
    }

    verified_points: list[ConsensusPoint] = []

    for idx, point in enumerate(card.consensus_brief):
        surviving_quotes: list[VerifiedQuote] = []

        for quote in point.quotes:
            source_text = normalized_corpus.get(quote.source_id)
            if not source_text:
                report.dropped_quotes += 1
                report.reasons.append(
                    f"Claim #{idx + 1}: missing raw source text for '{quote.source_id}'."
                )
                continue

            if normalize_for_match(quote.verbatim_quote) in source_text:
                surviving_quotes.append(quote.model_copy(update={"verified": True}))
            else:
                report.dropped_quotes += 1
                report.reasons.append(
                    f"Claim #{idx + 1}: quote not found verbatim in '{quote.source_id}'."
                )

        if surviving_quotes:
            verified_source_ids = list(
                dict.fromkeys(q.source_id for q in surviving_quotes)
            )
            verified_points.append(
                point.model_copy(
                    update={
                        "quotes": surviving_quotes,
                        "supporting_source_ids": verified_source_ids,
                    }
                )
            )
            report.kept_claims += 1
        else:
            report.dropped_claims += 1
            report.reasons.append(
                f"Claim #{idx + 1} DROPPED: zero verified quotes survived."
            )

    if not verified_points:
        report.reasons.append("CARD REJECTED: no verified consensus claims remain.")
        return None, report

    verified_card = card.model_copy(update={"consensus_brief": verified_points})
    report.card_passed = True
    return verified_card, report