# src/pipeline/build/telegram_poster.py
import json
import os
import urllib.request
from pathlib import Path

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "@BroadsheetBrief").strip()
LATEST_JSON = Path("dist/data/en/latest.json")
STATE_FILE = Path("dist/data/posted_tg.json")
SITE_URL = "https://broadsheetbrief.in"

def post_new_stories():
    if not TOKEN or not CHAT_ID or not LATEST_JSON.exists():
        print("[telegram] Skipped (missing token/chat_id or latest.json)")
        return

    posted = set(json.loads(STATE_FILE.read_text())) if STATE_FILE.exists() else set()
    stories = json.loads(LATEST_JSON.read_text(encoding="utf-8")).get("stories", [])

    # Prioritize multi-source stories; cap at 3 per edition to avoid channel spam
    candidates = [s for s in stories if s.get("event_id") not in posted and len(s.get("sources", [])) >= 2][:3]
    if not candidates:
        print("[telegram] No new multi-source stories to post.")
        return

    api_url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    for s in candidates:
        eid = s["event_id"]
        src_count = len(s.get("sources", []))
        first_pt = (s.get("consensus_brief") or [{}])[0].get("text", "")
        link = f"{SITE_URL}/s/en/{eid}"
        text = f"📰 *{s['headline']}*\n\n{first_pt}\n\n🔍 {src_count} sources verified → {link}"

        payload = json.dumps({"chat_id": CHAT_ID, "text": text, "parse_mode": "Markdown"}).encode("utf-8")
        req = urllib.request.Request(api_url, data=payload, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=15):
                posted.add(eid)
                print(f"[telegram] Posted {eid}")
        except Exception as exc:
            print(f"[telegram] Failed {eid}: {exc}")

    # Keep last 300 IDs
    STATE_FILE.write_text(json.dumps(list(posted)[-300:], indent=2), encoding="utf-8")

if __name__ == "__main__":
    post_new_stories()