// functions/api/rails.js — Cloudflare Pages Edge Function (60s live cache)

const TOURNAMENTS = [
  ["epl", "Premier League", "soccer/eng.1", false],
  ["ucl", "UEFA Champions League", "soccer/uefa.champions", false],
  ["uel", "UEFA Europa League", "soccer/uefa.europa", false],
  ["uecl", "UEFA Conference League", "soccer/uefa.europa.conf", false],
  ["laliga", "La Liga", "soccer/esp.1", false],
  ["bundesliga", "Bundesliga", "soccer/ger.1", false],
  ["seriea", "Serie A", "soccer/ita.1", false],
  ["ligue1", "Ligue 1", "soccer/fra.1", false],
  ["nba", "NBA", "basketball/nba", false],
  ["nhl", "NHL", "hockey/nhl", false],
  ["atp", "ATP Tennis", "tennis/atp", false],
  ["wta", "WTA Tennis", "tennis/wta", false],
  ["f1", "Formula 1", "racing/f1", false],
  ["ufc", "UFC / MMA", "mma/ufc", false],
  ["fifa", "FIFA International", "soccer/fifa.world", true],
  ["euro", "UEFA Euro", "soccer/uefa.euro", true],
  ["copa", "Copa América", "soccer/conmebol.america", true],
  ["cricket_int", "International Cricket", "cricket/8039", true],
  ["ipl", "IPL Cricket", "cricket/8048", true],
  ["t20wc", "ICC T20 World Cup", "cricket/8604", true],
  ["olympics", "Olympic Games", "olympics/summer", true],
];

function yyyymmdd(offsetDays = 0) {
  const d = new Date(Date.now() + offsetDays * 86400000);
  return d.toISOString().slice(0, 10).replace(/-/g, "");
}

async function fetchTrends(geo) {
  try {
    const resp = await fetch(`https://trends.google.com/trending/rss?geo=${geo}`, {
      headers: { "User-Agent": "BroadsheetBrief/2.4" },
    });
    if (!resp.ok) return [];
    const xml = await resp.text();
    const items = [];
    const blocks = xml.split("<item>").slice(1, 11);
    for (const block of blocks) {
      const title = (block.match(/<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?<\/title>/) || [])[1] || "";
      const traffic = (block.match(/<ht:approx_traffic>(.*?)<\/ht:approx_traffic>/) || [])[1] || "";
      const url = (block.match(/<link>(.*?)<\/link>/) || [])[1] || "https://trends.google.com/trending";
      if (title.trim()) items.push({ title: title.trim(), traffic: traffic.trim(), url: url.trim() });
    }
    return items;
  } catch {
    return [];
  }
}

async function fetchLeague([code, label, path, isPeriodic], dates) {
  const eventsById = new Map();
  for (const day of dates) {
    try {
      const resp = await fetch(
        `https://site.api.espn.com/apis/site/v2/sports/${path}/scoreboard?dates=${day}`,
        { headers: { "User-Agent": "BroadsheetBrief/2.4" } }
      );
      if (!resp.ok) continue;
      const data = await resp.json();
      for (const ev of data.events || []) {
        eventsById.set(String(ev.id || ev.name), ev);
      }
    } catch {
      continue;
    }
  }

  const rawEvents = [...eventsById.values()];
  if (rawEvents.length === 0) return null;

  let liveCount = 0;
  let upcomingCount = 0;
  const matches = rawEvents.slice(0, 10).map((ev) => {
    const st = ev?.status?.type || {};
    const state = st.state || "pre";
    const status = st.shortDetail || st.description || "Scheduled";
    if (state === "in") liveCount += 1;
    else if (state === "pre") upcomingCount += 1;

    const comps = ev?.competitions?.[0]?.competitors || [];
    if (comps.length >= 2) {
      const [t1, t2] = comps;
      return {
        name: ev.shortName || ev.name || "",
        home: t1?.team?.abbreviation || t1?.team?.displayName || "",
        home_score: t1?.score || "",
        away: t2?.team?.abbreviation || t2?.team?.displayName || "",
        away_score: t2?.score || "",
        status,
        state,
        date: ev.date || "",
      };
    }
    return { name: ev.name || "", home: "", home_score: "", away: "", away_score: "", status, state, date: ev.date || "" };
  });

  const rank = { in: 0, pre: 1, post: 2 };
  matches.sort((a, b) => (rank[a.state] ?? 3) - (rank[b.state] ?? 3) || a.date.localeCompare(b.date));

  let score = liveCount * 100 + upcomingCount * 20 + matches.length;
  if (isPeriodic && (liveCount > 0 || upcomingCount > 0)) score += 50;

  return {
    score,
    code,
    board: {
      label,
      is_live: liveCount > 0,
      live_count: liveCount,
      upcoming_count: upcomingCount,
      is_periodic: isPeriodic,
      matches: matches.slice(0, 6),
    },
  };
}

export async function onRequestGet() {
  const dates = [yyyymmdd(0), yyyymmdd(1)];
  const [trendsIN, trendsUS, leagueResults] = await Promise.all([
    fetchTrends("IN"),
    fetchTrends("US"),
    Promise.all(TOURNAMENTS.map((t) => fetchLeague(t, dates))),
  ]);

  const active = leagueResults.filter(Boolean).sort((a, b) => b.score - a.score);
  const sports_scoreboards = {};
  for (const item of active) {
    sports_scoreboards[item.code] = item.board;
  }

  return new Response(
    JSON.stringify({
      generated_at: new Date().toISOString(),
      trends: { IN: trendsIN, US: trendsUS },
      sports_scoreboards,
    }),
    {
      headers: {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "public, s-maxage=60, stale-while-revalidate=120",
      },
    }
  );
}