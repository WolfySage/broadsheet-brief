"""
src/pipeline/cluster/event_grouper.py

Stage 2 (v2): Clusters articles, extracts smart Proper-Noun & inferred keywords,
classifies Broadsheet sections + sport tags, flags BREAKING stories, and maintains
a 7-day rolling thread index so developing stories stack chronologically.

Run from project root: python -m src.pipeline.cluster.event_grouper
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.pipeline.cluster.embedder import (
    clean_html,
    compute_tfidf_vectors,
    cosine_similarity,
)
from src.pipeline.cluster.taxonomy import (
    classify_section_and_sport,
    extract_smart_keywords,
    load_taxonomy,
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
RAW_DIR = PROJECT_ROOT / "data" / "raw"
OUT_PATH = PROJECT_ROOT / "data" / "clusters_latest.json"
THREADS_PATH = PROJECT_ROOT / "data" / "active_threads.json"


def _make_event_id(seed: str) -> str:
    digest = hashlib.sha1(seed.encode("utf-8")).hexdigest()[:10]
    return f"evt_{digest}"


def _parse_iso(ts: str) -> datetime:
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return datetime.now(timezone.utc)


def _load_active_threads(now: datetime, max_age_days: int = 7) -> list[dict]:
    if not THREADS_PATH.exists():
        return []
    cutoff = now - timedelta(days=max_age_days)
    with THREADS_PATH.open("r", encoding="utf-8") as f:
        threads = json.load(f)
    return [t for t in threads if _parse_iso(t.get("last_seen", "")) >= cutoff]


def _match_existing_thread(
    lead_headline: str,
    urls: list[str],
    existing_threads: list[dict],
) -> dict | None:
    """Reuse an existing thread_id if any URL overlaps or headlines match closely."""
    url_set = set(urls)
    for t in existing_threads:
        if url_set & set(t.get("seen_urls", [])):
            return t

    if not existing_threads:
        return None

    docs = [lead_headline] + [t["lead_headline"] for t in existing_threads]
    vecs = compute_tfidf_vectors(docs)
    best_thread = None
    best_score = 0.0
    for idx, t in enumerate(existing_threads):
        score = cosine_similarity(vecs[0], vecs[idx + 1])
        if score >= 0.45 and score > best_score:
            best_score = score
            best_thread = t
    return best_thread


def cluster_articles(
    articles: list[dict],
    similarity_threshold: float = 0.24,
) -> list[dict]:
    if not articles:
        return []

    taxonomy = load_taxonomy()
    now = datetime.now(timezone.utc)
    existing_threads = _load_active_threads(now)

    docs = [
        f"{a.get('title', '')} {a.get('title', '')} {clean_html(a.get('text', ''))[:400]}"
        for a in articles
    ]
    vectors = compute_tfidf_vectors(docs)

    groups: list[list[int]] = []
    for idx, vec in enumerate(vectors):
        best_group = -1
        best_score = 0.0
        for g_idx, member_indices in enumerate(groups):
            score = max(cosine_similarity(vec, vectors[m]) for m in member_indices)
            if score >= similarity_threshold and score > best_score:
                best_score = score
                best_group = g_idx

        if best_group >= 0:
            groups[best_group].append(idx)
        else:
            groups.append([idx])

    clusters: list[dict] = []
    threads_by_id = {t["event_id"]: t for t in existing_threads}

    for member_indices in groups:
        members = [articles[i] for i in member_indices]
        distinct_sources = sorted({m["source_id"] for m in members})
        distinct_langs = sorted({m["language"] for m in members})
        primary_lang = members[0].get("language", "en")
        headlines = [m["title"] for m in members]
        urls = [m["url"] for m in members]

        # Smart proper-noun keywords + section/sport classification
        keywords = extract_smart_keywords(headlines, primary_lang, taxonomy, limit=6)
        source_sections = [m.get("section", "general") for m in members]
        dominant_source_section = Counter(source_sections).most_common(1)[0][0]
        combined_text = " ".join(headlines) + " " + clean_html(members[0].get("text", ""))[:300]
        section, sport_tag = classify_section_and_sport(
            combined_text, dominant_source_section, taxonomy
        )

        # BREAKING detection: newest article < 2 hours old AND >= 2 distinct sources
        newest_ts = max(_parse_iso(m["published_at"]) for m in members)
        is_recent = (now - newest_ts) <= timedelta(hours=2)
        if len(distinct_sources) >= 2 and is_recent:
            status_flag = "BREAKING"
        elif len(distinct_sources) >= 2:
            status_flag = "CONFIRMED"
        else:
            status_flag = "DEVELOPING"

        # Persistent Story Threading (stack updates instead of duplicating)
        matched_thread = _match_existing_thread(members[0]["title"], urls, existing_threads)
        if matched_thread:
            event_id = matched_thread["event_id"]
            seen_urls = set(matched_thread.get("seen_urls", []))
            timeline = list(matched_thread.get("timeline_updates", []))
            for m in members:
                if m["url"] not in seen_urls:
                    timeline.append(
                        {
                            "timestamp": m["published_at"],
                            "headline": m["title"][:200],
                            "source_name": m["source_name"],
                            "url": m["url"],
                        }
                    )
                    seen_urls.add(m["url"])
            timeline = sorted(timeline, key=lambda x: x["timestamp"], reverse=True)[:8]
        else:
            event_id = _make_event_id("|".join(sorted(urls)))
            seen_urls = set(urls)
            timeline = []

        threads_by_id[event_id] = {
            "event_id": event_id,
            "lead_headline": members[0]["title"],
            "last_seen": now.isoformat(),
            "seen_urls": sorted(seen_urls),
            "timeline_updates": timeline,
        }

        image_url = next((m["image_url"] for m in members if m.get("image_url")), None)

        clusters.append(
            {
                "event_id": event_id,
                "lead_headline": members[0]["title"],
                "section": section,
                "sport_tag": sport_tag,
                "status_flag": status_flag,
                "image_url": image_url,
                "article_count": len(members),
                "source_count": len(distinct_sources),
                "sources": distinct_sources,
                "languages": distinct_langs,
                "keywords": keywords,
                "timeline_updates": timeline,
                "articles": members,
            }
        )

    with THREADS_PATH.open("w", encoding="utf-8") as f:
        json.dump(list(threads_by_id.values()), f, ensure_ascii=False, indent=2)

    clusters.sort(
        key=lambda c: (c["status_flag"] == "BREAKING", c["source_count"], c["article_count"]),
        reverse=True,
    )
    return clusters


def main() -> None:
    snapshots = sorted(RAW_DIR.glob("snapshot_*.json"))
    if not snapshots:
        raise FileNotFoundError("No snapshots found in data/raw/. Run run_ingest.py first.")

    latest_snapshot = snapshots[-1]
    with latest_snapshot.open("r", encoding="utf-8") as f:
        articles = json.load(f)

    clusters = cluster_articles(articles)
    by_section = Counter(c["section"] for c in clusters)
    by_sport = Counter(c["sport_tag"] for c in clusters if c["sport_tag"])
    multi_source = [c for c in clusters if c["source_count"] >= 2]

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_snapshot": latest_snapshot.name,
        "total_articles": len(articles),
        "total_clusters": len(clusters),
        "multi_source_clusters": len(multi_source),
        "clusters": clusters,
    }

    with OUT_PATH.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"Loaded {len(articles)} articles from {latest_snapshot.name}")
    print(f"Built {len(clusters)} clusters ({len(multi_source)} multi-source)")
    print(f"By section: {dict(by_section)}")
    print(f"By sport:   {dict(by_sport)}\n")

    print("Sample Multi-Source & Section Clusters:")
    for c in clusters[:8]:
        print(
            f"  [{c['status_flag']} | {c['section']} | {c['source_count']} src] "
            f"{c['lead_headline'][:72]} | tags={c['keywords'][:4]}"
        )


if __name__ == "__main__":
    main()