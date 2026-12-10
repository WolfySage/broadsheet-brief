"""
tests/test_guardrail.py

Offline unit tests proving fabricated claims and misattributed quotes
are automatically stripped before compilation.
"""

from datetime import datetime, timezone

from src.pipeline.schemas import (
    ConsensusPoint,
    SourceBrief,
    StoryCard,
    VerifiedQuote,
)
from src.pipeline.verify.guardrail import verify_story_card


def _sample_sources() -> list[SourceBrief]:
    now = datetime(2026, 12, 8, 3, 0, tzinfo=timezone.utc)
    return [
        SourceBrief(
            source_id="guardian_api",
            source_name="The Guardian",
            language="en",
            article_title="India lower house passes delimitation bill",
            canonical_url="https://www.theguardian.com/world/2026/dec/delimitation-bill",
            published_at=now,
            focus_summary="Focuses on electoral redistribution and parliamentary voting margins.",
        ),
        SourceBrief(
            source_id="bbc_hindi",
            source_name="BBC News Hindi",
            language="hi",
            article_title="लोकसभा में परिसीमन विधेयक पारित",
            canonical_url="https://www.bbc.com/hindi/articles/delimitation-2026",
            published_at=now,
            focus_summary="सीटों के विस्तार और महिला आरक्षण के प्रावधानों पर केंद्रित।",
        ),
    ]


def test_valid_english_and_hindi_quotes_pass() -> None:
    raw_sources = {
        "guardian_api": "India’s lower house passed the Delimitation Bill, 2026 after a heated debate.",
        "bbc_hindi": "लोकसभा ने नई जनगणना के आधार पर सीटों के पुनर्गठन का विधेयक पारित किया।",
    }

    card = StoryCard(
        event_id="evt_delimitation_2026",
        language="en",
        headline="India's lower house passes Delimitation Bill 2026",
        consensus_brief=[
            ConsensusPoint(
                text="The lower house passed the Delimitation Bill tied to census-based seat readjustment.",
                supporting_source_ids=["guardian_api", "bbc_hindi"],
                quotes=[
                    VerifiedQuote(
                        source_id="guardian_api",
                        # Straight apostrophe tests Unicode normalization against curly ’ in source
                        verbatim_quote="India's lower house passed the Delimitation Bill, 2026",
                    ),
                    VerifiedQuote(
                        source_id="bbc_hindi",
                        verbatim_quote="सीटों के पुनर्गठन का विधेयक पारित किया",
                    ),
                ],
            )
        ],
        sources=_sample_sources(),
    )

    verified_card, report = verify_story_card(card, raw_sources)

    assert verified_card is not None
    assert report.card_passed is True
    assert report.kept_claims == 1
    assert report.dropped_claims == 0
    assert all(q.verified for q in verified_card.consensus_brief[0].quotes)


def test_fabricated_claim_is_dropped_while_verified_claim_survives() -> None:
    raw_sources = {
        "guardian_api": "Opposition leader Gadi Eisenkot announced an emergency coalition deal.",
        "bbc_hindi": "नेतन्याहू को हटाने के लिए अगले सप्ताह विश्वास मत होना बाकी है।",
    }

    card = StoryCard(
        event_id="evt_knesset_2026",
        language="en",
        headline="Israeli opposition announces emergency coalition pending vote",
        status_flag="PENDING_PROCEDURAL_CONFIRMATION",
        consensus_brief=[
            ConsensusPoint(
                text="Gadi Eisenkot announced an emergency coalition deal.",
                supporting_source_ids=["guardian_api"],
                quotes=[
                    VerifiedQuote(
                        source_id="guardian_api",
                        verbatim_quote="Gadi Eisenkot announced an emergency coalition deal",
                    )
                ],
            ),
            ConsensusPoint(
                text="Netanyahu formally resigned and left the country on Tuesday.",
                supporting_source_ids=["guardian_api"],
                quotes=[
                    VerifiedQuote(
                        source_id="guardian_api",
                        verbatim_quote="Netanyahu formally resigned and left the country",
                    )
                ],
            ),
        ],
        sources=_sample_sources(),
    )

    verified_card, report = verify_story_card(card, raw_sources)

    assert verified_card is not None
    assert report.card_passed is True
    assert report.kept_claims == 1
    assert report.dropped_claims == 1
    assert len(verified_card.consensus_brief) == 1
    assert "Gadi Eisenkot" in verified_card.consensus_brief[0].text


def test_fully_hallucinated_card_is_rejected() -> None:
    raw_sources = {
        "guardian_api": "The central bank held its final policy meeting of the year.",
        "bbc_hindi": "केंद्रीय बैंक की साल की आखिरी बैठक संपन्न हुई।",
    }

    card = StoryCard(
        event_id="evt_hallucinated_01",
        language="en",
        headline="Central bank cuts interest rates to zero percent",
        consensus_brief=[
            ConsensusPoint(
                text="The central bank slashed interest rates to zero percent overnight.",
                supporting_source_ids=["guardian_api"],
                quotes=[
                    VerifiedQuote(
                        source_id="guardian_api",
                        verbatim_quote="slashed interest rates to zero percent overnight",
                    )
                ],
            )
        ],
        sources=_sample_sources(),
    )

    verified_card, report = verify_story_card(card, raw_sources)

    assert verified_card is None
    assert report.card_passed is False
    assert report.dropped_claims == 1