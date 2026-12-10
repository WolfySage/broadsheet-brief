"""
src/pipeline/ingest/live_rails.py

Fetches live Google Trends RSS (IN + Global) and dynamic ESPN Sports Scoreboards.
- Uses a 3-day rolling window so upcoming fixtures always appear.
- Auto-activates periodic tournaments (ICC, IPL, FIFA, Euros, Olympics) only when active.
- Ranks currently LIVE sports first, followed by upcoming (<24h), then recent finals.
- Preserves last-known-good data on transient network errors.

Run from project root: python -m src.pipeline.ingest.live_rails
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import feedparser
import requests

PROJECT_ROOT = Path(__file__).resolve().parents[3]
OUT_PATH = PROJECT_ROOT / "dist" / "data" / "rails.json"
USER_AGENT = "BroadsheetBrief/2.3 (+https://github.com/wolfysage)"

# (code, display_label, esnp_path, is_periodic_tournament)
TOURNAMENT_REGISTRY = [
    # --- Year-Round Core Leagues ---
    ("epl", "Premier League", "soccer/eng.1", False),
    ("ucl", "UEFA Champions League", "soccer/uefa.champions", False),
    ("uel", "UEFA Europa League", "soccer/uefa.europa", False),
    ("uecl", "UEFA Conference League", "soccer/uefa.europa.conf", False),
    ("laliga", "La Liga", "soccer/esp.1", False),
    ("bundesliga", "Bundesliga", "soccer/ger.1", False),
    ("seriea", "Serie A", "soccer/ita.1", False),
    ("ligue1", "Ligue 1", "soccer/fra.1", False),
    ("nba", "NBA", "basketball/nba", False),
    ("nhl", "NHL", "hockey/nhl", False),
    ("atp", "ATP Tennis", "tennis/atp", False),
    ("wta", "WTA Tennis", "tennis/wta", False),
    ("f1", "Formula 1", "racing/f1", False),
    ("ufc", "UFC / MMA", "mma/ufc", False),
    # --- Periodic & Major Events (Auto-activate only when matches exist) ---
    ("fifa", "FIFA International", "soccer/fifa.world", True),
    ("euro", "UEFA Euro", "soccer/uefa.euro", True),
    ("copa", "Copa América", "soccer/conmebol.america", True),
    ("cricket_int", "International Cricket", "cricket/8039", True),
    ("ipl", "IPL Cricket", "cricket/8048", True),
    ("t20wc", "ICC T20 World Cup", "cricket/8604", True),
    ("olympics", "Olympic Games", "olympics/summer", True),
]


def _load_existing_cache() -> dict:
    if not OUT_PATH.exists():
        return {}
    try:
        return json.loads(OUT_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def fetch_google_trends(geo: str, fallback: list[dict], limit: int = 10) -> list[dict]:
    url = f"https://trends.google.com/trending/rss?geo={geo}"
    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=12)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.content)
        items = [
            {
                "title": entry.get("title", "").strip(),
                "traffic": entry.get("ht_approx_traffic", ""),
                "url": entry.get("link", "https://trends.google.com/trending"),
                "published": entry.get("published", ""),
            }
            for entry in parsed.entries[:limit]
            if entry.get("title")
        ]
        return items if items else fallback
    except Exception as exc:
        print(f"[rails] Google Trends ({geo}) fallback used ({exc})")
        return fallback


def fetch_dynamic_scoreboards(existing_boards: dict) -> dict[str, dict]:
    now = datetime.now(timezone.utc)
    # ESPN rejects YYYYMMDD-YYYYMMDD ranges on soccer endpoints (HTTP 400);
    # query today and tomorrow individually and deduplicate by event ID.
    target_dates = [
        now.strftime("%Y%m%d"),
        (now + timedelta(days=1)).strftime("%Y%m%d"),
    ]

    collected: list[tuple[int, str, dict]] = []

    for code, label, sport_path, is_periodic in TOURNAMENT_REGISTRY:
        url = f"https://site.api.espn.com/apis/site/v2/sports/{sport_path}/scoreboard"
        raw_events_by_id: dict[str, dict] = {}
        fetch_ok = False

        for day_str in target_dates:
            try:
                resp = requests.get(
                    url,
                    params={"dates": day_str},
                    headers={"User-Agent": USER_AGENT},
                    timeout=8,
                )
                if resp.status_code == 404:
                    continue
                resp.raise_for_status()
                fetch_ok = True
                for ev in resp.json().get("events", []):
                    ev_id = str(ev.get("id") or ev.get("name"))
                    raw_events_by_id[ev_id] = ev
            except Exception:
                continue

        if not fetch_ok and not is_periodic and code in existing_boards:
            collected.append((1, code, existing_boards[code]))
            continue

        raw_events = list(raw_events_by_id.values())
        if not raw_events:
            continue

        matches: list[dict] = []
        live_count = 0
        upcoming_count = 0

        for ev in raw_events[:10]:
            st = ev.get("status", {}).get("type", {})
            state_code = st.get("state", "pre")
            status_text = st.get("shortDetail") or st.get("description") or "Scheduled"

            if state_code == "in":
                live_count += 1
            elif state_code == "pre":
                upcoming_count += 1

            comp = (ev.get("competitions") or [{}])[0]
            competitors = comp.get("competitors") or []

            if len(competitors) >= 2:
                t1, t2 = competitors[0], competitors[1]
                matches.append(
                    {
                        "name": ev.get("shortName") or ev.get("name", ""),
                        "home": t1.get("team", {}).get("abbreviation") or t1.get("team", {}).get("displayName", ""),
                        "home_score": t1.get("score", ""),
                        "away": t2.get("team", {}).get("abbreviation") or t2.get("team", {}).get("displayName", ""),
                        "away_score": t2.get("score", ""),
                        "status": status_text,
                        "state": state_code,
                        "date": ev.get("date", ""),
                    }
                )
            else:
                matches.append(
                    {
                        "name": ev.get("name", ""),
                        "home": "",
                        "home_score": "",
                        "away": "",
                        "away_score": "",
                        "status": status_text,
                        "state": state_code,
                        "date": ev.get("date", ""),
                    }
                )

        state_rank = {"in": 0, "pre": 1, "post": 2}
        matches.sort(key=lambda m: (state_rank.get(m["state"], 3), m["date"]))

        activity_score = (live_count * 100) + (upcoming_count * 20) + len(matches)
        if is_periodic and (live_count > 0 or upcoming_count > 0):
            activity_score += 50

        collected.append(
            (
                activity_score,
                code,
                {
                    "label": label,
                    "is_live": live_count > 0,
                    "live_count": live_count,
                    "upcoming_count": upcoming_count,
                    "is_periodic": is_periodic,
                    "matches": matches[:6],
                },
            )
        )

    collected.sort(key=lambda item: item[0], reverse=True)
    ordered = {code: board for _, code, board in collected}
    return ordered if ordered else existing_boards


def main() -> None:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    cache = _load_existing_cache()

    trends_in = fetch_google_trends("IN", cache.get("trends", {}).get("IN", []))
    trends_us = fetch_google_trends("US", cache.get("trends", {}).get("US", []))
    boards = fetch_dynamic_scoreboards(cache.get("sports_scoreboards", {}))

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "trends": {"IN": trends_in, "US": trends_us},
        "sports_scoreboards": boards,
    }
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    live_leagues = [k.upper() for k, v in boards.items() if v.get("is_live")]
    print(
        f"[rails] Saved Trends (IN={len(trends_in)}, US={len(trends_us)}) & "
        f"{len(boards)} active boards (LIVE now: {live_leagues or 'None'}) "
        f"-> {OUT_PATH.relative_to(PROJECT_ROOT)}"
    )


if __name__ == "__main__":
    main()