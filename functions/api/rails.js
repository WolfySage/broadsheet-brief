// functions/api/rails.js
// Cloudflare Pages Edge Function: 60s live sports scoreboards, Google Trends, and edge geo.

const ESPN_LEAGUES = [
  { key: "uel", label: "UEFA Europa League", path: "soccer/uefa.europa" },
  { key: "uecl", label: "UEFA Conference League", path: "soccer/uefa.europa.conf" },
  { key: "ucl", label: "UEFA Champions League", path: "soccer/uefa.champions" },
  { key: "epl", label: "Premier League", path: "soccer/eng.1" },
  { key: "laliga", label: "La Liga", path: "soccer/esp.1" },
  { key: "bundesliga", label: "Bundesliga", path: "soccer/ger.1" },
  { key: "seriea", label: "Serie A", path: "soccer/ita.1" },
  { key: "ligue1", label: "Ligue 1", path: "soccer/fra.1" },
  { key: "nba", label: "NBA", path: "basketball/nba" },
  { key: "nhl", label: "NHL", path: "hockey/nhl" },
  { key: "atp", label: "ATP Tennis", path: "tennis/atp" },
];

const STATE_ORDER = { in: 0, pre: 1, post: 2 };

function decodeXml(str = "") {
  return str
    .replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, "$1")
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .trim();
}

async function fetchTrends(geo) {
  try {
    const res = await fetch(`https://trends.google.com/trending/rss?geo=${geo}`, {
      headers: { "User-Agent": "Mozilla/5.0 (compatible; BroadsheetBrief/2.4)" },
    });
    if (!res.ok) return [];
    const xml = await res.text();
    const items = [];
    const itemRegex = /<item>([\s\S]*?)<\/item>/g;
    let match;

    while ((match = itemRegex.exec(xml)) !== null && items.length < 10) {
      const block = match[1];
      const titleMatch = block.match(/<title>([\s\S]*?)<\/title>/);
      const trafficMatch = block.match(/<ht:approx_traffic>([\s\S]*?)<\/ht:approx_traffic>/);
      const newsUrlMatch = block.match(/<ht:news_item_url>([\s\S]*?)<\/ht:news_item_url>/);

      const title = titleMatch ? decodeXml(titleMatch[1]) : "";
      if (!title) continue;

      const traffic = trafficMatch ? decodeXml(trafficMatch[1]) : "";
      const directNewsUrl = newsUrlMatch ? decodeXml(newsUrlMatch[1]) : "";
      const safeUrl =
        directNewsUrl && directNewsUrl.startsWith("http")
          ? directNewsUrl
          : `https://www.google.com/search?q=${encodeURIComponent(title)}&tbm=nws`;

      items.push({ title, traffic, url: safeUrl });
    }
    return items;
  } catch {
    return [];
  }
}

async function fetchLeague(league) {
  try {
    const res = await fetch(
      `https://site.api.espn.com/apis/site/v2/sports/${league.path}/scoreboard`,
      { headers: { "User-Agent": "BroadsheetBrief/2.4" } }
    );
    if (!res.ok) return null;
    const data = await res.json();
    const events = data.events || [];
    if (!events.length) return null;

    const matches = events.map((ev) => {
      const comp = (ev.competitions && ev.competitions[0]) || {};
      const competitors = comp.competitors || [];
      const home = competitors.find((c) => c.homeAway === "home") || competitors[0] || {};
      const away = competitors.find((c) => c.homeAway === "away") || competitors[1] || {};
      const statusObj = ev.status || {};
      const typeObj = statusObj.type || {};
      const state = typeObj.state || "pre"; // "in" | "pre" | "post"

      return {
        name: ev.shortName || ev.name || "",
        home: home.team?.abbreviation || home.team?.shortDisplayName || "",
        away: away.team?.abbreviation || away.team?.shortDisplayName || "",
        home_score: home.score ?? "0",
        away_score: away.score ?? "0",
        status: typeObj.shortDetail || typeObj.detail || "Scheduled",
        state,
        date: ev.date || "",
      };
    });

    // Sort strictly: LIVE ("in") -> Upcoming ("pre") -> Completed ("post"), then by start time
    matches.sort((a, b) => {
      const sDiff = (STATE_ORDER[a.state] ?? 3) - (STATE_ORDER[b.state] ?? 3);
      if (sDiff !== 0) return sDiff;
      return (a.date || "").localeCompare(b.date || "");
    });

    const liveCount = matches.filter((m) => m.state === "in").length;
    const upcomingCount = matches.filter((m) => m.state === "pre").length;

    return {
      key: league.key,
      payload: {
        label: league.label,
        is_live: liveCount > 0,
        live_count: liveCount,
        upcoming_count: upcomingCount,
        is_periodic: false,
        matches, // Uncapped: returns all active, overlapping, and recent matches
      },
    };
  } catch {
    return null;
  }
}

export async function onRequestGet(context) {
  const cf = context.request.cf || {};
  const geo = {
    city: cf.city || "Delhi",
    country: cf.country || "IN",
    lat: cf.latitude ? Number(cf.latitude) : 28.6139,
    lon: cf.longitude ? Number(cf.longitude) : 77.209,
    timezone: cf.timezone || "Asia/Kolkata",
  };

  const [inTrends, usTrends, ...leagueResults] = await Promise.all([
    fetchTrends("IN"),
    fetchTrends("US"),
    ...ESPN_LEAGUES.map(fetchLeague),
  ]);

  const sports_scoreboards = {};
  for (const item of leagueResults) {
    if (item && item.payload.matches.length > 0) {
      sports_scoreboards[item.key] = item.payload;
    }
  }

  const body = {
    generated_at: new Date().toISOString(),
    geo,
    trends: { IN: inTrends, US: usTrends },
    sports_scoreboards,
  };

  return new Response(JSON.stringify(body), {
    status: 200,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      // Browsers always revalidate; Cloudflare Edge caches for 60 seconds
      "Cache-Control": "public, max-age=0, s-maxage=60",
    },
  });
}