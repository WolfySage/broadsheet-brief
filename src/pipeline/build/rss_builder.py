# src/pipeline/build/rss_builder.py
import json
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

SITE_URL = "https://broadsheetbrief.in"
LATEST_JSON = Path("dist/data/en/latest.json")
OUT_XML = Path("dist/rss.xml")

def build_rss():
    if not LATEST_JSON.exists():
        return
    data = json.loads(LATEST_JSON.read_text(encoding="utf-8"))
    stories = data.get("stories", [])[:25]
    now_rfc = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")

    items = []
    for s in stories:
        eid = s.get("event_id", "")
        title = escape(s.get("headline", "Broadsheet Brief Story"))
        link = f"{SITE_URL}/s/en/{eid}"
        bullets = [p.get("text", "") for p in s.get("consensus_brief", [])[:2]]
        desc = escape(" • ".join(bullets) or "Multi-source verified coverage on Broadsheet Brief.")
        items.append(
            f"    <item>\n"
            f"      <title>{title}</title>\n"
            f"      <link>{link}</link>\n"
            f"      <guid isPermaLink=\"true\">{link}</guid>\n"
            f"      <description>{desc}</description>\n"
            f"    </item>"
        )

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0">\n'
        '  <channel>\n'
        '    <title>Broadsheet Brief — The news, cross-examined.</title>\n'
        f'    <link>{SITE_URL}</link>\n'
        '    <description>Multi-source verified news with corroborated facts and verbatim quotes.</description>\n'
        f'    <lastBuildDate>{now_rfc}</lastBuildDate>\n'
        + "\n".join(items)
        + "\n  </channel>\n</rss>\n"
    )
    OUT_XML.write_text(xml, encoding="utf-8")
    print(f"[rss] Wrote {len(items)} items -> {OUT_XML}")

if __name__ == "__main__":
    build_rss()