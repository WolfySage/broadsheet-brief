"""
src/pipeline/verify/synthesizer.py

Stage 3 (v2.3): Converts categorized clusters into Pydantic-validated StoryCards,
applies editorial_overrides.yaml, enforces the 30% single-sport dominance cap,
extracts clean Proper Nouns & Noun Phrases via Gemini, and runs every card
through the deterministic anti-hallucination guardrail.

Run from project root: python -m src.pipeline.verify.synthesizer
"""

from __future__ import annotations

import json
import math
import os
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv

from src.pipeline.cluster.embedder import clean_html
from src.pipeline.schemas import (
    ConsensusPoint,
    DivergencePoint,
    SourceBrief,
    StoryCard,
    TimelineUpdate,
    VerifiedQuote,
)
from src.pipeline.verify.guardrail import verify_story_card

PROJECT_ROOT = Path(__file__).resolve().parents[3]
LANG_CONFIG_PATH = PROJECT_ROOT / "config" / "languages.yaml"
OVERRIDES_PATH = PROJECT_ROOT / "config" / "editorial_overrides.yaml"
CLUSTERS_PATH = PROJECT_ROOT / "data" / "clusters_latest.json"
DATA_DIR = PROJECT_ROOT / "data"


def _truncate(text: str, max_len: int) -> str:
    text = text.strip()
    if len(text) <= max_len:
        return text
    return text[: max_len - 3].rstrip() + "..."


def _load_overrides() -> dict:
    if not OVERRIDES_PATH.exists():
        return {}
    with OVERRIDES_PATH.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _match_pinned_dossier(cluster: dict, dossiers: list[dict]) -> str | None:
    """Attach a dossier ID if the cluster matches an active pinned dossier."""
    haystack = (
        cluster.get("lead_headline", "") + " " + " ".join(cluster.get("keywords", []))
    ).lower()
    for d in dossiers:
        if not d.get("active", False):
            continue
        if any(kw.lower() in haystack for kw in d.get("match_keywords", [])):
            return d["id"]
    return None


def _dedupe_cluster_sources(articles: list[dict]) -> list[dict]:
    by_source: dict[str, dict] = {}
    for art in articles:
        sid = art["source_id"]
        clean_len = len(clean_html(art.get("text", "")))
        if sid not in by_source or clean_len > len(clean_html(by_source[sid].get("text", ""))):
            by_source[sid] = art
    return list(by_source.values())


def _build_raw_corpus(articles: list[dict]) -> dict[str, str]:
    corpus: dict[str, str] = {}
    for art in articles:
        title = clean_html(art.get("title", ""))
        body = clean_html(art.get("text", ""))
        corpus[art["source_id"]] = f"{title}. {body}".strip()
    return corpus


def _build_source_briefs(
    articles: list[dict],
    target_lang: str,
    llm_summaries: dict[str, dict] | None = None,
) -> list[SourceBrief]:
    briefs: list[SourceBrief] = []
    for art in articles:
        sid = art["source_id"]
        title = _truncate(clean_html(art.get("title", "Untitled story")), 300)
        if len(title) < 5:
            title = f"Report: {title}"

        clean_body = clean_html(art.get("text", ""))
        override = (llm_summaries or {}).get(sid, {})

        raw_focus = override.get("focus_summary") or clean_body or title
        focus_summary = _truncate(raw_focus, 260)
        if len(focus_summary) < 15:
            focus_summary = _truncate(f"{title} — {focus_summary}", 260)

        unique_detail = override.get("unique_detail")
        if unique_detail:
            unique_detail = _truncate(str(unique_detail), 220)

        briefs.append(
            SourceBrief(
                source_id=sid,
                source_name=art.get("source_name", sid),
                language=art.get("language", "en"),
                article_title=title,
                canonical_url=art["url"],
                published_at=art.get("published_at") or datetime.now(timezone.utc).isoformat(),
                focus_summary=focus_summary,
                unique_detail=unique_detail,
                is_translated_fallback=(art.get("language") != target_lang),
                is_curated_default=bool(art.get("is_curated_default", True)),
            )
        )
    return briefs


def _parse_timeline(raw_updates: list[dict]) -> list[TimelineUpdate]:
    updates: list[TimelineUpdate] = []
    for item in raw_updates[:8]:
        headline = _truncate(clean_html(item.get("headline", "")), 200)
        if len(headline) < 8:
            continue
        updates.append(
            TimelineUpdate(
                timestamp=item["timestamp"],
                headline=headline,
                source_name=item["source_name"],
                url=item["url"],
            )
        )
    return updates


def _synthesize_extractive(
    cluster: dict,
    target_lang: str,
    dossier_id: str | None,
) -> tuple[StoryCard | None, dict[str, str]]:
    """Zero-API-key deterministic builder guaranteed to produce grounded StoryCards."""
    articles = _dedupe_cluster_sources(cluster["articles"])
    native_articles = [a for a in articles if a.get("language") == target_lang]
    if native_articles:
        articles = native_articles
    raw_corpus = _build_raw_corpus(articles)
    sources = _build_source_briefs(articles, target_lang)

    lead_title = native_articles[0]["title"] if native_articles else cluster["lead_headline"]
    headline = _truncate(clean_html(lead_title), 180)
    if len(headline) < 10:
        headline = f"Breaking update: {headline}"

    consensus_points: list[ConsensusPoint] = []
    for art in articles[:3]:
        sid = art["source_id"]
        full_text = raw_corpus[sid]
        if len(full_text) < 15:
            continue

        quote_slice = full_text[:220].strip()
        if len(quote_slice) < 15:
            continue

        claim_text = _truncate(clean_html(art.get("text", "")) or clean_html(art["title"]), 280)
        if len(claim_text) < 10:
            claim_text = headline

        consensus_points.append(
            ConsensusPoint(
                text=claim_text,
                supporting_source_ids=[sid],
                quotes=[VerifiedQuote(source_id=sid, verbatim_quote=quote_slice)],
            )
        )

    if not consensus_points:
        return None, raw_corpus

    has_native = any(a.get("language") == target_lang for a in articles)
    card = StoryCard(
        event_id=cluster["event_id"],
        language=target_lang,
        section=cluster.get("section", "general"),
        sport_tag=cluster.get("sport_tag"),
        headline=headline,
        status_flag=cluster.get("status_flag", "DEVELOPING"),
        parent_topic=dossier_id,
        image_url=cluster.get("image_url"),
        keywords=cluster.get("keywords", [])[:10],
        consensus_brief=consensus_points,
        divergences=[],
        timeline_updates=_parse_timeline(cluster.get("timeline_updates", [])),
        sources=sources,
        synthesized_from_fallback=(not has_native),
    )
    return card, raw_corpus


def _call_gemini_json(prompt: str, api_key: str, model: str) -> dict:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }
    resp = requests.post(
        url,
        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
        json=payload,
        timeout=15,
    )
    resp.raise_for_status()
    text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
    return json.loads(text)


def _synthesize_with_llm(
    cluster: dict,
    target_lang: str,
    lang_name: str,
    api_key: str,
    model: str,
    dossier_id: str | None,
) -> tuple[StoryCard | None, dict[str, str]]:
    articles = _dedupe_cluster_sources(cluster["articles"])
    raw_corpus = _build_raw_corpus(articles)

    source_blocks = [
        f"[source_id={art['source_id']} | outlet={art['source_name']} | lang={art['language']}]\n"
        f"{raw_corpus[art['source_id']][:1800]}"
        for art in articles
    ]

    prompt = f"""You are a precise news editor synthesizing a Layered Story Card in {lang_name} ({target_lang}).
Return ONLY a JSON object with these exact keys:
- "headline": string (10-160 chars, natural journalistic {lang_name})
- "status_flag": "BREAKING" | "CONFIRMED" | "DEVELOPING" | "PENDING_PROCEDURAL_CONFIRMATION"
- "keywords": list of 3-5 clean Proper Nouns or meaningful Noun Phrases in {lang_name}.
  STRICT KEYWORD RULES:
  * Write strictly in pure {lang_name} script. NEVER mix Latin/English/German words into Devanagari headlines or keywords.
  * NEVER output standalone verbs (e.g. "करने", "जाता", "making"), bare adjectives, months alone ("December"), or standalone numbers ("1st", "Two").
  * Combine modifiers with their noun into a meaningful phrase when needed (e.g. "फर्जी पदक", "1st woman president", "Indian Navy").
  * Normalize standalone nationality adjectives to their country noun (e.g. "German" -> "Germany", "Pakistani" -> "Pakistan").
- "consensus_brief": list of 1-3 objects with "text", "supporting_source_ids", and "quotes" ([{{"source_id", "verbatim_quote"}}])
- "divergences": list of 0-2 objects with "topic", "description", "outlets_involved" (>=2)
- keywords: Return 3–5 concise named entities or multi-word phrases in the target language (e.g., in Hindi: "कॉफी विद करण", "दिल्ली नगर निगम", "सेल्फ सर्विस रिपेयर"). NEVER split a proper noun or title into separate single words, NEVER include generic verbs/stopwords, and NEVER output English words in Hindi shards.
- "source_summaries": object mapping each source_id to {{"focus_summary", "unique_detail"}}

CRITICAL RULE: Every "verbatim_quote" MUST be copied verbatim from the source text below.

SOURCES:
{chr(10).join(source_blocks)}
"""
    data = _call_gemini_json(prompt, api_key, model)
    sources = _build_source_briefs(articles, target_lang, data.get("source_summaries"))

    consensus_points = [
        ConsensusPoint(
            text=_truncate(p["text"], 280),
            supporting_source_ids=p["supporting_source_ids"],
            quotes=[
                VerifiedQuote(
                    source_id=q["source_id"],
                    verbatim_quote=_truncate(q["verbatim_quote"], 500),
                )
                for q in p["quotes"]
            ],
        )
        for p in data.get("consensus_brief", [])
    ]

    divergences = [
        DivergencePoint(
            topic=_truncate(d["topic"], 80),
            description=_truncate(d["description"], 320),
            outlets_involved=d["outlets_involved"],
        )
        for d in data.get("divergences", [])
        if len(d.get("outlets_involved", [])) >= 2
    ]

    has_native = any(a.get("language") == target_lang for a in articles)
    card = StoryCard(
        event_id=cluster["event_id"],
        language=target_lang,
        section=cluster.get("section", "general"),
        sport_tag=cluster.get("sport_tag"),
        headline=_truncate(data["headline"], 180),
        status_flag=data.get("status_flag", cluster.get("status_flag", "CONFIRMED")),
        parent_topic=dossier_id,
        image_url=cluster.get("image_url"),
        keywords=(data.get("keywords") or cluster.get("keywords", []))[:8],
        consensus_brief=consensus_points,
        divergences=divergences,
        timeline_updates=_parse_timeline(cluster.get("timeline_updates", [])),
        sources=sources,
        synthesized_from_fallback=(not has_native),
    )
    return card, raw_corpus


def _cap_sports_dominance(
    sport_clusters: list[dict],
    max_items: int = 10,
    max_share: float = 0.30,
) -> list[dict]:
    """Ensure no single sport (e.g. cricket) exceeds 30% of the Sports desk."""
    per_sport_limit = max(1, math.floor(max_items * max_share))
    selected: list[dict] = []
    counts: Counter[str] = Counter()

    for c in sport_clusters:
        tag = c.get("sport_tag") or "general_sport"
        if counts[tag] < per_sport_limit:
            selected.append(c)
            counts[tag] += 1
        if len(selected) >= max_items:
            break
    return selected


def select_balanced_clusters(
    clusters: list[dict],
    target_lang: str,
    blocked_ids: set[str],
    allow_cross_lingual_fallback: bool = False,
    per_section_limit: int = 8,
) -> list[dict]:
    """Select balanced coverage across all Broadsheet sections while enforcing sports cap."""
    eligible = [c for c in clusters if c["event_id"] not in blocked_ids]
    native = [c for c in eligible if target_lang in c.get("languages", [])]
    fallback_multi = [
        c for c in eligible
        if target_lang not in c.get("languages", []) and c["source_count"] >= 2
    ]

    by_section: dict[str, list[dict]] = defaultdict(list)
    for c in native:
        by_section[c.get("section", "general")].append(c)

    selected: list[dict] = []
    seen_ids: set[str] = set()

    for sec, items in by_section.items():
        if sec == "sports":
            picked = _cap_sports_dominance(items, max_items=10, max_share=0.30)
        else:
            picked = items[:per_section_limit]
        for c in picked:
            if c["event_id"] not in seen_ids:
                selected.append(c)
                seen_ids.add(c["event_id"])

    if allow_cross_lingual_fallback:
        for c in fallback_multi[:6]:
            if c["event_id"] not in seen_ids:
                selected.append(c)
                seen_ids.add(c["event_id"])

    selected.sort(
        key=lambda c: (c["status_flag"] == "BREAKING", c["source_count"], c["article_count"]),
        reverse=True,
    )
    return selected


def main() -> None:
    load_dotenv(PROJECT_ROOT / ".env")
    api_key = os.getenv("LLM_API_KEY", "").strip()
    model = os.getenv("LLM_MODEL", "gemini-3.8-flash").strip()
    mode = f"LIVE LLM ({model})" if api_key else "EXTRACTIVE (Zero-API-Key Mode)"

    if not CLUSTERS_PATH.exists():
        raise FileNotFoundError("data/clusters_latest.json not found. Run event_grouper.py first.")

    with LANG_CONFIG_PATH.open("r", encoding="utf-8") as f:
        lang_cfg = yaml.safe_load(f)
    with CLUSTERS_PATH.open("r", encoding="utf-8") as f:
        cluster_data = json.load(f)

    overrides = _load_overrides()
    blocked_ids = set(overrides.get("block_event_ids", []))
    dossiers = overrides.get("pinned_dossiers", [])

    clusters = cluster_data.get("clusters", [])
    print(f"Stage 3 Synthesizer (v2.3) starting in {mode}...")

    for lang_code, meta in lang_cfg.get("languages", {}).items():
        if not meta.get("enabled", False):
            continue

        chosen = select_balanced_clusters(
            clusters,
            lang_code,
            blocked_ids,
            allow_cross_lingual_fallback=False,
        )
        verified_cards: list[dict] = []
        rejected = 0

        llm_limit = 50 if lang_code != "en" else 20
        for idx, cluster in enumerate(chosen):
            dossier_id = _match_pinned_dossier(cluster, dossiers)
            try:
                if api_key and idx < llm_limit:
                    draft_card, raw_corpus = _synthesize_with_llm(
                        cluster, lang_code, meta["name"], api_key, model, dossier_id
                    )
                    time.sleep(0.8)
                else:
                    draft_card, raw_corpus = _synthesize_extractive(
                        cluster, lang_code, dossier_id
                    )
            except Exception as exc:
                print(f"  [{lang_code}] Synthesis error on {cluster['event_id']}: {exc}")
                draft_card, raw_corpus = _synthesize_extractive(
                    cluster, lang_code, dossier_id
                )

            if draft_card is None:
                rejected += 1
                continue

            verified_card, report = verify_story_card(draft_card, raw_corpus)
            if verified_card is not None:
                verified_cards.append(verified_card.model_dump(mode="json"))
            else:
                rejected += 1
                print(f"  [{lang_code}] Guardrail rejected {cluster['event_id']}: {report.reasons}")

        out_path = DATA_DIR / f"verified_cards_{lang_code}.json"
        with out_path.open("w", encoding="utf-8") as f:
            json.dump(verified_cards, f, ensure_ascii=False, indent=2)

        sec_counts = Counter(c["section"] for c in verified_cards)
        print(
            f"  [{lang_code}] Verified {len(verified_cards)} cards (rejected: {rejected}) "
            f"| sections={dict(sec_counts)}"
        )


if __name__ == "__main__":
    main()