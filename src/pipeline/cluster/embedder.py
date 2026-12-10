"""
src/pipeline/cluster/embedder.py

Lightweight, Unicode-safe (English + Devanagari) TF-IDF vectorizer for offline clustering.
Designed as a swappable backend so multilingual API/local embeddings can drop in later.
"""

from __future__ import annotations

import html
import math
import re
from collections import Counter

TOKEN_RE = re.compile(r"[a-zA-Z0-9\u0900-\u097F]{2,}")

STOPWORDS = {
    # English
    "the", "and", "for", "that", "with", "from", "this", "have", "are", "was",
    "were", "will", "would", "could", "should", "been", "being", "has", "had",
    "not", "but", "what", "who", "when", "where", "why", "how", "all", "its",
    "into", "over", "after", "about", "more", "than", "their", "they", "them",
    "his", "her", "she", "him", "you", "your", "our", "out", "new", "says",
    "said", "amid", "says", "bbc", "news",
    # Hindi (common function words)
    "के", "का", "की", "को", "में", "से", "है", "हैं", "था", "थे", "थी", "पर",
    "ने", "और", "एक", "यह", "वह", "इस", "उस", "कर", "कि", "भी", "नहीं", "लिए",
    "साथ", "गया", "गई", "गए", "हो", "रहा", "रही", "रहे", "तक", "बाद", "द्वारा",
}


def clean_html(raw: str) -> str:
    """Decode HTML entities, strip HTML tags, and collapse whitespace."""
    unescaped = html.unescape(raw or "")
    no_tags = re.sub(r"<[^>]+>", " ", unescaped)
    return re.sub(r"\s+", " ", html.unescape(no_tags)).strip()


def tokenize(text: str) -> list[str]:
    tokens = TOKEN_RE.findall(clean_html(text).lower())
    return [t for t in tokens if t not in STOPWORDS]


def compute_tfidf_vectors(docs: list[str]) -> list[dict[str, float]]:
    """Return L2-normalized sparse TF-IDF vectors for a list of documents."""
    tokenized_docs = [tokenize(d) for d in docs]
    doc_count = len(tokenized_docs)
    if doc_count == 0:
        return []

    df: Counter[str] = Counter()
    for tokens in tokenized_docs:
        df.update(set(tokens))

    vectors: list[dict[str, float]] = []
    for tokens in tokenized_docs:
        tf = Counter(tokens)
        vec: dict[str, float] = {}
        for term, count in tf.items():
            idf = math.log((1 + doc_count) / (1 + df[term])) + 1.0
            vec[term] = (1.0 + math.log(count)) * idf

        norm = math.sqrt(sum(v * v for v in vec.values()))
        if norm > 0:
            vec = {k: v / norm for k, v in vec.items()}
        vectors.append(vec)

    return vectors


def cosine_similarity(v1: dict[str, float], v2: dict[str, float]) -> float:
    """Exact cosine similarity between two L2-normalized sparse vectors."""
    if not v1 or not v2:
        return 0.0
    if len(v1) > len(v2):
        v1, v2 = v2, v1
    return sum(weight * v2.get(term, 0.0) for term, weight in v1.items())