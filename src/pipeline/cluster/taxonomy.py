"""
src/pipeline/cluster/taxonomy.py

Extracts proper nouns/entities (EN + HI), normalizes demonyms (e.g. German -> Germany),
infers higher-order domains, enforces word-boundary sports classification, and routes
clusters into the finalized Broadsheet desks.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import yaml

from src.pipeline.cluster.embedder import STOPWORDS, clean_html

PROJECT_ROOT = Path(__file__).resolve().parents[3]
TAXONOMY_PATH = PROJECT_ROOT / "config" / "taxonomy.yaml"

HI_DOMAIN_LABELS = {
    "Policy & Elections": "नीति और चुनाव",
    "History & Culture": "इतिहास और संस्कृति",
    "Geopolitics": "भू-राजनीति",
    "War & Peace": "युद्ध और शांति",
    "Economy & Markets": "अर्थव्यवस्था",
    "Science & Tech": "विज्ञान और तकनीक",
    "Environment & Climate": "पर्यावरण और जलवायु",
    "Sports": "खेल",
    "Entertainment": "मनोरंजन",
    "Health": "स्वास्थ्य",
    "Economy": "अर्थव्यवस्था",  
    "Judiciary": "न्यायपालिका",
}

EN_ENTITY_RE = re.compile(
    r"\b(?:[A-Z]{2,5}(?:-[0-9]+)?|[A-Z][a-z]+(?:'s)?(?:\s+[A-Z][a-z]+){0,2})\b"
)
HI_WORD_RE = re.compile(r"[\u0900-\u097F]{3,}")

EXTRA_IGNORED = {
    "One", "Two", "Three", "Four", "Five", "First", "Second", "Third",
    "Up", "Down", "Out", "Off", "Close", "Far", "LIVE", "Live", "Years", "Year",
}


def load_taxonomy() -> dict:
    with TAXONOMY_PATH.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _has_term(text_lower: str, term: str) -> bool:
    t = term.lower()
    if t.isascii():
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", text_lower))
    return t in text_lower


def extract_smart_keywords(
    headlines: list[str],
    lang: str,
    taxonomy: dict,
    limit: int = 6,
) -> list[str]:
    combined = " ".join(clean_html(h) for h in headlines)
    combined_lower = combined.lower()
    demonym_map = taxonomy.get("demonym_map", {})
    tags: list[str] = []

    def _add(tag: str) -> None:
        clean = tag.strip().removesuffix("'s")
        if not clean:
            return
        # Normalize demonyms (e.g. "German" -> "Germany", "Syrians" -> "Syria")
        normalized = demonym_map.get(clean.lower(), clean)
        if all(normalized.lower() != existing.lower() for existing in tags):
            tags.append(normalized)

    matched_nations: list[str] = []
    nation_pool = taxonomy.get("nations", {}).get(lang, []) + taxonomy.get("nations", {}).get("en", [])
    for nation in nation_pool:
        if _has_term(combined_lower, nation):
            if nation not in matched_nations:
                matched_nations.append(nation)
                _add(nation)

    if len(matched_nations) >= 2:
        _add("Geopolitics" if lang == "en" else "भू-राजनीति")

    for domain, triggers in taxonomy.get("inferred_domains", {}).items():
        if any(_has_term(combined_lower, t) for t in triggers):
            label = HI_DOMAIN_LABELS.get(domain, domain) if lang == "hi" else domain
            if lang == "hi" and label == domain and domain.isascii():
                continue  # Never leak unmapped English domain tags into Hindi
            _add(label)

    if lang == "en":
        ignored = set(taxonomy.get("ignored_proper_nouns", [])) | EXTRA_IGNORED
        counts: Counter[str] = Counter()
        for h in headlines:
            for match in EN_ENTITY_RE.findall(clean_html(h)):
                token = match.strip()
                if token in ignored or token.lower() in STOPWORDS or len(token) < 2:
                    continue
                parts = token.split()
                while parts and parts[0] in ignored:
                    parts.pop(0)
                if parts:
                    candidate = " ".join(parts)
                    if candidate not in ignored:
                        counts[candidate] += 1
        for entity, _ in counts.most_common(limit):
            _add(entity)
    else:
        hi_stop = set(taxonomy.get("hindi_stopwords", [])) | STOPWORDS
        counts = Counter(w for w in HI_WORD_RE.findall(combined) if w not in hi_stop)
        for word, _ in counts.most_common(limit):
            _add(word)

    return tags[:limit]


def classify_section_and_sport(
    text: str,
    source_section: str | None,
    taxonomy: dict,
    urls: list[str] | None = None,
) -> tuple[str, str | None]:
    text_lower = clean_html(text).lower()
    url_blob = " ".join(urls or []).lower()

    # 1. Specialist single-beat feeds stay in their beat
    if source_section in {"sci_tech", "entertainment", "environment_climate", "culture", "misc"}:
        return source_section, None

    # 2. Strict Sports detection (works across both English & Hindi generalist outlets)
    for sport, triggers in taxonomy.get("sports_subtags", {}).items():
        if any(_has_term(text_lower, t) for t in triggers):
            return "sports", sport

    if source_section == "sports":
        return "sports", "general_sport"

    # 3. Investigative / Editorial check
    editorial_triggers = taxonomy.get("editorial_signals", [])
    if source_section == "weekly_editorial" or any(
        _has_term(text_lower, sig) or sig in url_blob for sig in editorial_triggers
    ):
        return "weekly_editorial", None

    # 4. Content-first routing for generalist outlets (National/International/Hindi dailies)
    content_priority = [
        ("War & Peace", "war_peace"),
        ("Environment & Climate", "environment_climate"),
        ("Science & Tech", "sci_tech"),
        ("Entertainment", "entertainment"),
        ("History & Culture", "culture"),
    ]
    domains = taxonomy.get("inferred_domains", {})
    for domain_key, target_sec in content_priority:
        if any(_has_term(text_lower, t) for t in domains.get(domain_key, [])):
            return target_sec, None

    # 5. Multi-nation stories -> international
    en_nations = taxonomy.get("nations", {}).get("en", []) + taxonomy.get("nations", {}).get("hi", [])
    found = {n for n in en_nations if _has_term(text_lower, n)}
    if len(found) >= 2:
        return "international", None

    # 6. Fallback to the feed's default desk (national or international)
    return source_section or "national", None