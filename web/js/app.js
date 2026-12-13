/* web/js/app.js — Broadsheet Brief (v2.5) by Atrangi Media & AtrangiLabs */

const DODO_TIP_URL = "https://checkout.dodopayments.com/buy/pdt_0NtriXzwnnTEp7aXek8kh?quantity=1";

const STORAGE_KEYS = {
  theme: "broadsheet_theme",
  lang: "broadsheet_default_lang",
  priority: "broadsheet_source_priority",
  muted: "broadsheet_muted_sources",
  hideRail: "broadsheet_hide_mobile_rail",
  trendGeo: "broadsheet_trend_geo",
};

const ATRANGI_PRODUCTS = [
  {
    name: "AtrangiLabs Utilities (Live Beta)",
    tagline: "Free, unlimited, zero-paywall browser tools: Exam Form Kit Builder (UPSC/SSC/CGL presets), PDF & Image resizers, and Age/CGPA calculators.",
    url: "https://atrangilabs.com",
    cta: "Open AtrangiLabs.com →",
  },
  {
    name: "ZeroRepeat Extension",
    tagline: "Stop YouTube repeats & declutter Google Search with local session memory — free for Chrome and Firefox.",
    url: "https://wolfysage.github.io/zerorepeat/",
    cta: "Get ZeroRepeat →",
  },
  {
    name: "Broadsheet Brief",
    tagline: "Multi-source verified news by Atrangi Media with zero paywalls, verified quotes, and custom outlet priority.",
    url: "https://broadsheetbrief.in",
    cta: "You are reading it",
  },
];

const state = {
  meta: null,
  rails: null,
  weatherCity: "",
  theme: "parchment",
  lang: "en",
  activeSection: "all",
  archiveMonth: "2026-12",
  stories: [],
  liveEventIds: new Set(),
  topKeywords: [],
  activeKeyword: "",
  activeFocusEventId: "",
  searchQuery: "",
  sourceSearchQuery: "",
  sourcePriority: [],
  mutedSources: new Set(),
  hideRailMobile: false,
  trendGeo: "IN",
  activeLeagueIndex: 0,
  promoSlideIndex: 0,
};

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatMonthLabel(yyyyMm) {
  const [y, m] = yyyyMm.split("-").map(Number);
  if (!y || !m) return yyyyMm;
  return new Date(y, m - 1, 1).toLocaleDateString("en-US", { month: "long", year: "numeric" });
}

function normalizeTz(str) {
  return str.replace(/GMT\+5:30|UTC\+5:30/g, "IST");
}

function formatLocalMatchTime(isoDate, fallbackStatus, matchState) {
  if (matchState === "in") {
    return `<span class="live-pill">● LIVE</span> ${escapeHtml(fallbackStatus || "In Progress")}`;
  }
  if (matchState === "post") {
    return escapeHtml(fallbackStatus || "FT");
  }
  if (!isoDate) return escapeHtml(fallbackStatus || "Scheduled");
  const lower = String(fallbackStatus || "").toLowerCase();
  if (lower.includes("ft") || lower.includes("final") || lower.includes("'") || lower.includes("half")) {
    return escapeHtml(fallbackStatus);
  }
  const dt = new Date(isoDate);
  if (Number.isNaN(dt.getTime())) return escapeHtml(fallbackStatus || "Scheduled");
  const formatted = dt.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "short",
  });
  return escapeHtml(normalizeTz(formatted));
}

function startLiveClock() {
  const clockEl = document.getElementById("liveClock");
  const tick = () => {
    const now = new Date();
    clockEl.textContent = normalizeTz(
      now.toLocaleString(undefined, {
        weekday: "short",
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
        timeZoneName: "short",
      })
    );
  };
  tick();
  setInterval(tick, 30000);
}

function describeWeatherCode(code) {
  if (code === 0) return "☀️ Clear";
  if (code <= 3) return "⛅ Cloudy";
  if (code === 45 || code === 48) return "🌫️ Foggy";
  if (code >= 51 && code <= 67) return "🌧️ Rain";
  if (code >= 71 && code <= 77) return "❄️ Snow";
  if (code >= 80 && code <= 82) return "🌦️ Showers";
  if (code >= 95) return "⛈️ Storm";
  return "🌤️ Fair";
}

async function loadLocalWeather(geo) {
  const el = document.getElementById("liveWeather");
  const city = geo?.city || "Delhi";
  const lat = geo?.lat ?? 28.6139;
  const lon = geo?.lon ?? 77.209;

  try {
    const resp = await fetch(
      `https://api.open-meteo.com/v1/forecast?latitude=${encodeURIComponent(lat)}&longitude=${encodeURIComponent(lon)}&current=temperature_2m,weather_code&timezone=auto`,
      { cache: "no-store" }
    );
    if (!resp.ok) return;
    const data = await resp.json();
    const temp = Math.round(data?.current?.temperature_2m);
    const cond = describeWeatherCode(data?.current?.weather_code);
    if (!Number.isNaN(temp)) {
      el.textContent = `${city} ${temp}°C ${cond}`;
      state.weatherCity = city;
    }
  } catch {
    el.textContent = city;
  }
}

async function fetchLiveRails(isInitial = false) {
  try {
    let resp = await fetch(`/api/rails?t=${Date.now()}`, { cache: "no-store" }).catch(() => null);
    if (!resp || !resp.ok) {
      resp = await fetch(`./data/rails.json?t=${Date.now()}`, { cache: "no-store" }).catch(() => null);
    }
    if (!resp || !resp.ok) return;
    const fresh = await resp.json();
    state.rails = fresh;

    if (fresh.geo && (isInitial || fresh.geo.city !== state.weatherCity)) {
      loadLocalWeather(fresh.geo);
    } else if (isInitial && !state.weatherCity) {
      loadLocalWeather(null);
    }

    if (!isInitial && state.activeSection !== "about") {
      const filtered = getFilteredStories();
      renderLeftRail(filtered);
      renderRightRail(filtered);
    }
  } catch {
    if (isInitial && !state.weatherCity) loadLocalWeather(null);
  }
}

function loadPreferences(meta) {
  const savedTheme = localStorage.getItem(STORAGE_KEYS.theme);
  state.theme = ["parchment", "midnight", "pastel"].includes(savedTheme) ? savedTheme : "parchment";

  const validLangs = new Set(meta.languages.map((l) => l.code));
  const savedLang = localStorage.getItem(STORAGE_KEYS.lang);
  state.lang = savedLang && validLangs.has(savedLang) ? savedLang : meta.default_language;

  state.hideRailMobile = localStorage.getItem(STORAGE_KEYS.hideRail) === "true";

  const savedGeo = localStorage.getItem(STORAGE_KEYS.trendGeo);
  if (savedGeo === "IN" || savedGeo === "US") state.trendGeo = savedGeo;

  let prevKnown = new Set();
  try {
    const savedPriority = JSON.parse(localStorage.getItem(STORAGE_KEYS.priority) || "null");
    if (Array.isArray(savedPriority) && savedPriority.length > 0) {
      prevKnown = new Set(savedPriority);
      const merged = [...savedPriority];
      for (const sid of meta.default_source_priority) {
        if (!merged.includes(sid)) merged.push(sid);
      }
      state.sourcePriority = merged;
    } else {
      state.sourcePriority = [...meta.default_source_priority];
    }
  } catch {
    state.sourcePriority = [...meta.default_source_priority];
  }

  const curated = new Set(meta.curated_default_sources || []);
  try {
    const savedMuted = JSON.parse(localStorage.getItem(STORAGE_KEYS.muted) || "null");
    if (Array.isArray(savedMuted)) {
      state.mutedSources = new Set(savedMuted);
      for (const sid of meta.default_source_priority || []) {
        if (!curated.has(sid) && !prevKnown.has(sid)) {
          state.mutedSources.add(sid);
        }
      }
    } else {
      state.mutedSources = new Set(
        (meta.default_source_priority || []).filter((sid) => !curated.has(sid))
      );
    }
  } catch {
    state.mutedSources = new Set();
  }
}

function savePreferences() {
  localStorage.setItem(STORAGE_KEYS.theme, state.theme);
  localStorage.setItem(STORAGE_KEYS.lang, state.lang);
  localStorage.setItem(STORAGE_KEYS.priority, JSON.stringify(state.sourcePriority));
  localStorage.setItem(STORAGE_KEYS.muted, JSON.stringify([...state.mutedSources]));
  localStorage.setItem(STORAGE_KEYS.hideRail, String(state.hideRailMobile));
  localStorage.setItem(STORAGE_KEYS.trendGeo, state.trendGeo);
}

function applyThemeAndDirection() {
  document.documentElement.setAttribute("data-theme", state.theme);
  document.getElementById("themeSelect").value = state.theme;

  const langObj = state.meta.languages.find((l) => l.code === state.lang);
  document.documentElement.lang = state.lang;
  document.documentElement.dir = langObj?.direction || "ltr";

  document.getElementById("leftRail").classList.toggle("hidden", state.hideRailMobile);
  document.getElementById("rightRail").classList.toggle("hidden", state.hideRailMobile);
  document.getElementById("toggleRailMobileBtn").textContent = state.hideRailMobile
    ? "Show Side Panels"
    : "Hide Side Panels";
}

function renderDailyQuote() {
  const el = document.getElementById("dailyQuoteBar");
  const q = state.meta?.daily_quotes?.[state.lang] || state.meta?.daily_quotes?.en;
  if (!q) {
    el.textContent = "";
    return;
  }
  el.textContent = `“${q.text}” — ${q.author}`;
}

function populateLanguageSelector() {
  const select = document.getElementById("languageSelect");
  select.innerHTML = state.meta.languages
    .map(
      (l) =>
        `<option value="${escapeHtml(l.code)}" ${l.code === state.lang ? "selected" : ""}>` +
        `${escapeHtml(l.native_name)} (${escapeHtml(l.code.toUpperCase())})</option>`
    )
    .join("");
}

function renderSectionTabs() {
  const container = document.getElementById("sectionTabs");
  const sections = state.meta.sections || [{ id: "all", label: "All" }];
  const allTabs = [
    ...sections,
    { id: "archive", label: "Archives" },
    { id: "about", label: "About" },
  ];

  container.innerHTML = allTabs
    .map(
      (tab) =>
        `<button type="button" class="tab ${state.activeSection === tab.id ? "active" : ""}" data-section="${escapeHtml(
          tab.id
        )}">${escapeHtml(tab.label)}</button>`
    )
    .join("");
}

function renderPriorityModal() {
  const container = document.getElementById("priorityList");
  const labels = state.meta.source_labels || {};
  const categories = state.meta.source_categories || {};
  const sourceLangs = state.meta.source_languages || {};
  const q = state.sourceSearchQuery.trim().toLowerCase();

  const langObj = state.meta.languages.find((l) => l.code === state.lang);
  document.getElementById("sourcesModalSubtitle").textContent =
    `Showing ${langObj?.name || state.lang} outlets grouped by desk. Saved locally in your browser.`;

  const grouped = new Map();
  state.sourcePriority.forEach((sid, globalIdx) => {
    if (sourceLangs[sid] && sourceLangs[sid] !== state.lang) return;

    const label = labels[sid] || sid;
    const cat = categories[sid] || "General";
    if (q && !label.toLowerCase().includes(q) && !cat.toLowerCase().includes(q) && !sid.toLowerCase().includes(q)) {
      return;
    }
    if (!grouped.has(cat)) grouped.set(cat, []);
    grouped.get(cat).push({ sid, label, globalIdx });
  });

  if (grouped.size === 0) {
    container.innerHTML = `<div class="meta-text">No outlets match your filter for this language.</div>`;
    return;
  }

  let html = "";
  for (const [cat, items] of grouped.entries()) {
    const rows = items
      .map(({ sid, label, globalIdx }) => {
        const isMuted = state.mutedSources.has(sid);
        return `
          <li class="priority-item ${isMuted ? "muted" : ""}">
            <span>${escapeHtml(label)}</span>
            <div class="priority-controls">
              <button type="button" data-action="up" data-sid="${escapeHtml(sid)}" ${globalIdx === 0 ? "disabled" : ""}>↑</button>
              <button type="button" data-action="down" data-sid="${escapeHtml(sid)}" ${globalIdx === state.sourcePriority.length - 1 ? "disabled" : ""}>↓</button>
              <button type="button" data-action="mute" data-sid="${escapeHtml(sid)}">${isMuted ? "Enable" : "Mute"}</button>
            </div>
          </li>
        `;
      })
      .join("");

    html += `
      <div>
        <h3 class="source-cat-heading">${escapeHtml(cat)}</h3>
        <ul class="priority-list">${rows}</ul>
      </div>
    `;
  }
  container.innerHTML = html;
}

function sortAndFilterSources(sources) {
  const rank = new Map(state.sourcePriority.map((sid, i) => [sid, i]));
  return sources
    .filter((s) => !state.mutedSources.has(s.source_id))
    .sort((a, b) => (rank.get(a.source_id) ?? 999) - (rank.get(b.source_id) ?? 999));
}

function getFilteredStories() {
  const q = state.searchQuery.trim().toLowerCase();

  return state.stories.filter((story) => {
    if (state.activeSection === "archive" && state.liveEventIds.has(story.event_id)) {
      return false;
    }
    if (state.activeFocusEventId && story.event_id !== state.activeFocusEventId) {
      return false;
    }
    if (state.activeSection !== "all" && state.activeSection !== "archive") {
      if (story.section !== state.activeSection) return false;
    }
    if (state.activeKeyword) {
      const kws = (story.keywords || []).map((k) => k.toLowerCase());
      if (!kws.includes(state.activeKeyword.toLowerCase())) return false;
    }
    if (!q) return true;
    const haystack = [
      story.headline,
      story.section,
      story.sport_tag || "",
      ...(story.keywords || []),
      ...(story.sources || []).map((s) => `${s.source_name} ${s.article_title}`),
    ]
      .join(" ")
      .toLowerCase();
    return haystack.includes(q);
  });
}

function renderInFocusStrip() {
  const el = document.getElementById("inFocusStrip");
  if (state.activeSection === "archive" || state.activeSection === "about") {
    el.classList.add("hidden");
    return;
  }

  const allFocus = state.meta?.in_focus?.[state.lang] || [];
  const relevant = allFocus.filter(
    (item) => state.activeSection === "all" || item.section === state.activeSection
  );

  if (relevant.length === 0) {
    el.classList.add("hidden");
    return;
  }

  el.innerHTML = relevant
    .map((item) => {
      const active = state.activeFocusEventId === item.event_id;
      return `
        <button type="button" class="focus-card-btn ${active ? "active" : ""}" data-focus-id="${escapeHtml(item.event_id)}">
          <div>
            <div class="meta-text">IN FOCUS • ${item.source_count} OUTLETS REPORTING</div>
            <strong>${escapeHtml(item.headline)}</strong>
          </div>
          <span class="meta-text" style="font-weight:700;white-space:nowrap;">${active ? "Show All ×" : "Read Coverage →"}</span>
        </button>
      `;
    })
    .join("");
  el.classList.remove("hidden");
}

function renderArchiveHeaderAndKeywords() {
  const headerEl = document.getElementById("archiveHeader");
  const bar = document.getElementById("archiveKeywordsBar");

  if (state.activeSection !== "archive") {
    headerEl.classList.add("hidden");
    bar.classList.add("hidden");
    return;
  }

  headerEl.textContent = formatMonthLabel(state.archiveMonth);
  headerEl.classList.remove("hidden");

  if (state.topKeywords.length === 0) {
    bar.classList.add("hidden");
    return;
  }

  bar.classList.remove("hidden");
  const pills = state.topKeywords.slice(0, 26).map((item) => {
    const active = state.activeKeyword.toLowerCase() === item.keyword.toLowerCase() ? "active" : "";
    return `<button type="button" class="kw-pill ${active}" data-kw="${escapeHtml(item.keyword)}">${escapeHtml(item.keyword)} (${item.mention_count})</button>`;
  });

  bar.innerHTML =
    `<button type="button" class="kw-pill ${state.activeKeyword === "" ? "active" : ""}" data-kw="">All Topics</button>` +
    pills.join("");
}

function renderAboutPage() {
  const el = document.getElementById("aboutPage");
  const slide = ATRANGI_PRODUCTS[state.promoSlideIndex % ATRANGI_PRODUCTS.length];

  el.innerHTML = `
    <div class="about-card">
      <h2>About Broadsheet Brief</h2>
      <p>
        <strong>Broadsheet Brief</strong> is an independent digital broadsheet published by <strong>Atrangi Media</strong>
        and engineered by <strong>AtrangiLabs</strong>. Every multi-source story surfaces corroborated facts backed by
        verbatim quotes verified through a deterministic guardrail—and lets you reorder or mute any outlet locally in your browser.
      </p>
      <div style="margin-top:0.75rem;display:flex;flex-wrap:wrap;gap:0.55rem;align-items:center;">
        <a class="rail-mini-btn" href="https://t.me/BroadsheetBrief" target="_blank" rel="noopener noreferrer" style="display:inline-flex;align-items:center;gap:0.35rem;text-decoration:none;">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M9.78 18.65l.28-4.23 7.68-6.92c.34-.31-.07-.46-.52-.19L7.74 13.3 3.64 12c-.88-.25-.89-.86.2-1.3l15.97-6.16c.73-.33 1.43.18 1.15 1.3l-2.72 12.81c-.19.91-.74 1.13-1.5.71L12.6 16.3l-1.99 1.93c-.23.23-.42.42-.83.42z"/></svg>
          Telegram
        </a>
        <a class="rail-mini-btn" href="https://x.com/BroadsheetBrief" target="_blank" rel="noopener noreferrer" style="display:inline-flex;align-items:center;gap:0.35rem;text-decoration:none;">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/></svg>
          @BroadsheetBrief
        </a>
        <a class="rail-mini-btn" href="https://instagram.com/broadsheetbrief" target="_blank" rel="noopener noreferrer" style="display:inline-flex;align-items:center;gap:0.35rem;text-decoration:none;">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="2" width="20" height="20" rx="5" ry="5"/><path d="M16 11.37A4 4 0 1 1 12.63 8 4 4 0 0 1 16 11.37z"/><line x1="17.5" y1="6.5" x2="17.51" y2="6.5"/></svg>
          Instagram
        </a>
        <a class="rail-mini-btn" href="/rss.xml" target="_blank" rel="noopener noreferrer" style="display:inline-flex;align-items:center;gap:0.35rem;text-decoration:none;">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 11a9 9 0 0 1 9 9"/><path d="M4 4a16 16 0 0 1 16 16"/><circle cx="5" cy="19" r="1" fill="currentColor"/></svg>
          RSS
        </a>
      </div>
      <p class="meta-text">
        Editorial tips &amp; corrections: <a href="mailto:editor@broadsheetbrief.in">editor@broadsheetbrief.in</a> •
        General inquiries: <a href="mailto:contact@broadsheetbrief.in">contact@broadsheetbrief.in</a>
      </p>
    </div>

    <div class="about-card">
      <h3>Support Independent Publishing (Tip Jar)</h3>
      <p class="meta-text">
        Broadsheet Brief is free with unlocked features for everyone. If it saves you time each day, voluntary contributions help keep our feeds and servers running:
      </p>

    <div class="support-grid">
        <div class="support-box" style="display:flex;flex-direction:column;justify-content:space-between;align-items:center;text-align:center;padding:1rem;">
          <div>
            <strong>Support Our Work</strong>
            <p class="meta-text" style="margin-top:0.35rem;">
              Help keep Broadsheet Brief independent, ad-free, and open to everyone.
            </p>
          </div>
          <div style="margin-top:0.85rem;">
            <a class="btn-secondary" href="${DODO_TIP_URL}" target="_blank" rel="noopener noreferrer" style="display:inline-block;text-decoration:none;padding:0.5rem 1rem;">
              ☕ Buy Us a Coffee →
            </a>
            <div class="meta-text" style="margin-top:0.5rem;font-size:0.75rem;">
              Cards • Apple Pay • Google Pay via Dodo
            </div>
          </div>
        </div>
        <div class="support-box" style="display:flex;flex-direction:column;align-items:center;text-align:center;padding:1rem;">
          <strong>UPI Support (India)</strong>
          <p class="meta-text" style="margin-top:0.35rem;">Scan with Paytm, GPay, PhonePe, or any UPI app.</p>
          <img src="./assets/upi-qr.jpg" alt="UPI QR Code" style="max-width:145px;border-radius:6px;margin:0.5rem auto 0;display:block;border:1px solid var(--border);" onerror="this.style.display='none'" />
        </div>
      </div>
    </div>

    <div class="about-card">
      <div class="rail-header-row">
        <h3>More from AtrangiLabs</h3>
        <button type="button" class="rail-mini-btn" id="nextPromoBtn">Next Product →</button>
      </div>
      <div class="promo-slide">
        <strong>${escapeHtml(slide.name)}</strong>
        <p style="margin:0.35rem 0 0.6rem;">${escapeHtml(slide.tagline)}</p>
        <a class="source-link" href="${escapeHtml(slide.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(slide.cta)}</a>
      </div>
    </div>
  `;
}

function renderLeftRail(filteredStories) {
  const container = document.getElementById("leftRailContent");
  const trends = state.rails?.trends?.[state.trendGeo] || [];

  const trendsHtml = trends.length
    ? `<ul class="trend-list">${trends
        .map(
          (t) => `
          <li class="trend-item">
            <a href="${escapeHtml(t.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(t.title)}</a>
            ${t.traffic ? `<span class="meta-text">${escapeHtml(t.traffic)}</span>` : ""}
          </li>
        `
        )
        .join("")}</ul>`
    : `<p class="meta-text">Live trends refresh every 60 seconds.</p>`;

  const entityCounts = new Map();
  for (const s of filteredStories) {
    for (const kw of s.keywords || []) {
      entityCounts.set(kw, (entityCounts.get(kw) || 0) + 1);
    }
  }
  const topEntities = [...entityCounts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 14);
  const entitiesHtml = topEntities
    .map(
      ([kw, count]) =>
        `<button type="button" class="kw-pill ${
          state.activeKeyword.toLowerCase() === kw.toLowerCase() ? "active" : ""
        }" data-rail-kw="${escapeHtml(kw)}">${escapeHtml(kw)} (${count})</button>`
    )
    .join("");

  container.innerHTML = `
    <div class="rail-section">
      <div class="rail-header-row">
        <h3 class="rail-title">Trending Now</h3>
        <div>
          <button type="button" class="rail-mini-btn ${state.trendGeo === "IN" ? "active" : ""}" data-geo="IN">IN</button>
          <button type="button" class="rail-mini-btn ${state.trendGeo === "US" ? "active" : ""}" data-geo="US">Global</button>
        </div>
      </div>
      ${trendsHtml}
    </div>

    <div class="rail-section">
      <div class="rail-header-row">
        <h3 class="rail-title">Key Topics</h3>
        ${
          state.activeKeyword
            ? `<button type="button" class="rail-mini-btn" data-rail-kw="">Clear ×</button>`
            : ""
        }
      </div>
      <div class="rail-chip-grid">${entitiesHtml || '<span class="meta-text">No topics in view.</span>'}</div>
    </div>

    <div class="rail-section" style="border-top:1px dashed var(--border);padding-top:0.75rem;">
      <h3 class="rail-title">Free Tools by AtrangiLabs</h3>
      <p class="meta-text" style="margin:0.35rem 0 0.5rem;">
        Exam Form Kit Builder (UPSC/SSC/CGL), PDF &amp; Image tools, and ZeroRepeat — free, unlimited, no paywalls.
      </p>
      <a class="source-link" href="https://atrangilabs.com" target="_blank" rel="noopener noreferrer">
        Visit AtrangiLabs.com →
      </a>
    </div>
  `;
}

function renderRightRail(filteredStories) {
  const container = document.getElementById("rightRailContent");
  const boards = state.rails?.sports_scoreboards || {};
  const availableCodes = Object.keys(boards);

  const currentCode = availableCodes[state.activeLeagueIndex % Math.max(1, availableCodes.length)];
  const currentBoard = currentCode ? boards[currentCode] : null;

  const leagueSelectorHtml = availableCodes
    .map((code) => {
      const isCurrent = code === currentCode;
      const isLive = Boolean(boards[code]?.is_live);
      return `<button type="button" class="rail-mini-btn ${isCurrent ? "active" : ""}" data-league-focus="${escapeHtml(
        code
      )}">${isLive ? "● " : ""}${escapeHtml(code.toUpperCase())}</button>`;
    })
    .join("");

  let scoresHtml = `<p class="meta-text">No live or upcoming fixtures right now.</p>`;
  if (currentBoard && currentBoard.matches && currentBoard.matches.length > 0) {
    scoresHtml = `<ul class="score-list">${currentBoard.matches
      .map((m) => {
        const localStatus = formatLocalMatchTime(m.date, m.status, m.state);
        const scoreLine =
          m.home && m.away
            ? `<div class="score-row"><span>${escapeHtml(m.away)}</span><span>${escapeHtml(m.away_score || "-")}</span></div>
               <div class="score-row"><span>${escapeHtml(m.home)}</span><span>${escapeHtml(m.home_score || "-")}</span></div>`
            : `<div class="score-row"><span>${escapeHtml(m.name)}</span></div>`;
        return `
          <li class="score-card">
            ${scoreLine}
            <div class="score-status">${localStatus}</div>
          </li>
        `;
      })
      .join("")}</ul>`;
  }

  const visualStory = filteredStories.find((s) => s.image_url) || state.stories.find((s) => s.image_url);
  const visualHtml = visualStory
    ? `
      <div class="rail-section">
        <h3 class="rail-title">Visual Spotlight</h3>
        <img
          src="${escapeHtml(visualStory.image_url)}"
          alt="${escapeHtml(visualStory.headline)}"
          style="width:100%;border-radius:6px;border:1px solid var(--border);margin-top:0.45rem;"
          loading="lazy"
        />
        <div class="meta-text" style="margin-top:0.35rem;">${escapeHtml(visualStory.headline)}</div>
      </div>
    `
    : "";

  container.innerHTML = `
    <div class="rail-section">
      <div class="rail-header-row">
        <h3 class="rail-title">Scores &amp; Fixtures</h3>
        <button type="button" class="rail-mini-btn" data-league-next="1">Next →</button>
      </div>
      <div class="league-pills">${leagueSelectorHtml}</div>
      ${
        currentBoard
          ? `<div class="meta-text" style="margin-bottom:0.45rem;font-weight:700;">${escapeHtml(currentBoard.label)} (${currentBoard.matches.length})</div>`
          : ""
      }
      ${scoresHtml}
    </div>
    ${visualHtml}
  `;
}

function getStoryShareUrl(story) {
  return `${window.location.origin}/s/${state.lang}/${encodeURIComponent(story.event_id)}`;
}

function closeAllShareMenus() {
  document.querySelectorAll(".share-dropdown-menu").forEach((m) => m.classList.add("hidden"));
}

function wrapCanvasText(ctx, text, x, y, maxWidth, lineHeight, maxLines) {
  const words = String(text || "").split(/\s+/);
  let line = "";
  let linesDrawn = 0;

  for (let n = 0; n < words.length; n++) {
    const testLine = line ? `${line} ${words[n]}` : words[n];
    if (ctx.measureText(testLine).width > maxWidth && line) {
      linesDrawn += 1;
      if (linesDrawn >= maxLines) {
        ctx.fillText(line.slice(0, -1) + "…", x, y);
        return y + lineHeight;
      }
      ctx.fillText(line, x, y);
      line = words[n];
      y += lineHeight;
    } else {
      line = testLine;
    }
  }
  if (line) {
    ctx.fillText(line, x, y);
    y += lineHeight;
  }
  return y;
}

async function downloadPortraitShareCard(eventId, itemEl) {
  const story = state.stories.find((s) => s.event_id === eventId);
  if (!story) return;

  const original = itemEl.textContent;
  itemEl.textContent = "Generating 4:5 PNG...";

  try {
    const canvas = document.createElement("canvas");
    canvas.width = 1080;
    canvas.height = 1350; // 4:5 mobile-friendly portrait ratio (Instagram / Reddit / WhatsApp)
    const ctx = canvas.getContext("2d");

    ctx.fillStyle = "#f7f3e8";
    ctx.fillRect(0, 0, 1080, 1350);
    ctx.strokeStyle = "#2c241b";
    ctx.lineWidth = 10;
    ctx.strokeRect(36, 36, 1008, 1278);

    const logoImg = await new Promise((resolve) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => resolve(null);
      img.src = "./assets/broadsheet-logo.png";
    });

    let mastheadX = 80;
    if (logoImg) {
      ctx.drawImage(logoImg, 80, 74, 84, 84);
      mastheadX = 182;
    }

    ctx.fillStyle = "#1b365d";
    ctx.font = "bold 40px Georgia, serif";
    ctx.fillText("BROADSHEET BRIEF", mastheadX, 116);
    ctx.fillStyle = "#6c6255";
    ctx.font = "italic 25px Georgia, serif";
    ctx.fillText("The news, cross-examined.", mastheadX, 152);

    ctx.strokeStyle = "#c9bfa8";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(80, 188);
    ctx.lineTo(1000, 188);
    ctx.stroke();

    const badgeText = `${story.status_flag.replace(/_/g, " ")}  •  ${(story.sources || []).length} SOURCES`;
    ctx.fillStyle = "#8b2635";
    ctx.font = "bold 24px system-ui, sans-serif";
    ctx.fillText(badgeText, 80, 242);

    ctx.fillStyle = "#1a1612";
    ctx.font = "bold 50px Georgia, serif";
    let y = wrapCanvasText(ctx, story.headline, 80, 316, 920, 62, 5);

    y += 32;
    ctx.fillStyle = "#6c6255";
    ctx.font = "bold 22px system-ui, sans-serif";
    ctx.fillText("CONSENSUS BRIEF", 80, y);
    y += 46;

    ctx.fillStyle = "#2c241b";
    ctx.font = "30px system-ui, sans-serif";
    const points = (story.consensus_brief || []).slice(0, 3);
    for (const pt of points) {
      if (y > 1130) break;
      y = wrapCanvasText(ctx, `• ${pt.text}`, 80, y, 920, 44, 4);
      y += 22;
    }

    ctx.strokeStyle = "#c9bfa8";
    ctx.beginPath();
    ctx.moveTo(80, 1210);
    ctx.lineTo(1000, 1210);
    ctx.stroke();

    ctx.fillStyle = "#1b365d";
    ctx.font = "bold 28px system-ui, sans-serif";
    ctx.fillText("broadsheetbrief.in", 80, 1266);
    ctx.fillStyle = "#6c6255";
    ctx.font = "23px system-ui, sans-serif";
    ctx.textAlign = "right";
    ctx.fillText("Read full verified coverage & quotes →", 1000, 1266);

    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `broadsheet-${story.event_id}.png`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    itemEl.textContent = "Card Downloaded ✓";
  } catch {
    itemEl.textContent = "Download failed";
  } finally {
    setTimeout(() => {
      itemEl.textContent = original;
      closeAllShareMenus();
    }, 1500);
  }
}

function renderStoryCard(story) {
  const visibleSources = sortAndFilterSources(story.sources || []);
  if (visibleSources.length === 0) return "";

  const statusMap = {
    BREAKING: "breaking",
    CONFIRMED: "confirmed",
    DEVELOPING: "developing",
    PENDING_PROCEDURAL_CONFIRMATION: "developing",
  };
  const statusClass = statusMap[story.status_flag] || "developing";
  const statusLabel = story.status_flag.replace(/_/g, " ");
  const langMeta = state.meta.languages.find((l) => l.code === state.lang);

  const fallbackBadge = story.synthesized_from_fallback
    ? `<span class="badge">${escapeHtml(langMeta?.fallback_notice || "Cross-lingual synthesis")}</span>`
    : "";

  const sportBadge = story.sport_tag
    ? `<span class="badge">${escapeHtml(story.sport_tag.replace("_", " "))}</span>`
    : "";

  const mediaHtml = story.image_url
    ? `
      <figure class="story-media">
        <img src="${escapeHtml(story.image_url)}" alt="${escapeHtml(story.headline)}" loading="lazy" />
        <figcaption>Cleared public-domain / open-license visual</figcaption>
      </figure>
    `
    : "";

  const consensusHtml = (story.consensus_brief || [])
    .map((point) => {
      const quotesHtml = (point.quotes || [])
        .map(
          (q) =>
            `<div class="quote-box">“${escapeHtml(q.verbatim_quote)}” — <strong>${escapeHtml(
              state.meta.source_labels[q.source_id] || q.source_id
            )}</strong></div>`
        )
        .join("");

      return `
        <li>
          <div>${escapeHtml(point.text)}</div>
          ${
            quotesHtml
              ? `<details class="quote-toggle"><summary>Verified quote (${point.quotes.length})</summary>${quotesHtml}</details>`
              : ""
          }
        </li>
      `;
    })
    .join("");

  const divergencesHtml =
    story.divergences && story.divergences.length > 0
      ? `
        <div class="section-label">Where Outlets Diverge</div>
        ${story.divergences
          .map(
            (d) => `
            <div class="divergence-box">
              <strong>${escapeHtml(d.topic)}:</strong> ${escapeHtml(d.description)}
              <div class="meta-text">Outlets: ${escapeHtml(d.outlets_involved.join(", "))}</div>
            </div>
          `
          )
          .join("")}
      `
      : "";

  const timelineHtml =
    story.timeline_updates && story.timeline_updates.length > 0
      ? `
        <div class="section-label">Developing Timeline</div>
        <ul class="timeline-list">
          ${story.timeline_updates
            .map(
              (u) => `
              <li>
                <span class="meta-text">${new Date(u.timestamp).toLocaleString()} • ${escapeHtml(u.source_name)}</span><br />
                <a href="${escapeHtml(u.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(u.headline)}</a>
              </li>
            `
            )
            .join("")}
        </ul>
      `
      : "";

  const sourcesHtml = visibleSources
    .map(
      (s, i) => `
      <details class="source-item" ${i === 0 ? "open" : ""}>
        <summary>
          <span>${escapeHtml(s.source_name)}</span>
          <span class="meta-text">${escapeHtml(s.language.toUpperCase())}</span>
        </summary>
        <div class="source-body">
          <div><strong>${escapeHtml(s.article_title)}</strong></div>
          <p>${escapeHtml(s.focus_summary)}</p>
          ${s.unique_detail ? `<p><em>Unique detail:</em> ${escapeHtml(s.unique_detail)}</p>` : ""}
          <a class="source-link" href="${escapeHtml(s.canonical_url)}" target="_blank" rel="noopener noreferrer">
            Read full article →
          </a>
        </div>
      </details>
    `
    )
    .join("");

  const tagsHtml = (story.keywords || [])
    .map((kw) => `<button type="button" class="tag-chip" data-card-kw="${escapeHtml(kw)}">${escapeHtml(kw)}</button>`)
    .join("");

  const shareUrl = getStoryShareUrl(story);
  const encUrl = encodeURIComponent(shareUrl);
  const encText = encodeURIComponent(`${story.headline} — Broadsheet Brief`);
  const menuItemStyle =
    "display:block;width:100%;text-align:left;padding:0.42rem 0.7rem;background:none;border:none;color:var(--ink);font-size:0.84rem;text-decoration:none;cursor:pointer;border-radius:4px;";

  return `
    <article class="story-card" id="story-${escapeHtml(story.event_id)}">
      <div class="card-badges" style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.4rem;">
        <div style="display:flex;flex-wrap:wrap;gap:0.4rem;align-items:center;">
          <span class="badge ${statusClass}">${escapeHtml(statusLabel)}</span>
          <span class="badge">${visibleSources.length} ${visibleSources.length === 1 ? "source" : "sources"}</span>
          ${sportBadge}
          ${fallbackBadge}
        </div>
        <div class="share-menu-wrap" style="position:relative;">
          <button type="button" class="rail-mini-btn" data-share-toggle="${escapeHtml(story.event_id)}" title="Share story">
            ↗ Share
          </button>
          <div class="share-dropdown-menu hidden" data-share-menu="${escapeHtml(story.event_id)}" style="position:absolute;right:0;top:calc(100% + 4px);min-width:175px;background:var(--surface);border:1px solid var(--border);border-radius:8px;box-shadow:0 8px 20px rgba(0,0,0,0.16);padding:0.35rem;z-index:50;">
            <button type="button" style="${menuItemStyle}" data-share-copy="${escapeHtml(shareUrl)}">🔗 Copy link</button>
            <a style="${menuItemStyle}" href="https://wa.me/?text=${encText}%20${encUrl}" target="_blank" rel="noopener noreferrer">💬 WhatsApp</a>
            <a style="${menuItemStyle}" href="https://twitter.com/intent/tweet?text=${encText}&url=${encUrl}" target="_blank" rel="noopener noreferrer">𝕏 Post on X</a>
            <a style="${menuItemStyle}" href="https://www.reddit.com/submit?url=${encUrl}&title=${encText}" target="_blank" rel="noopener noreferrer">🟠 Reddit</a>
            <a style="${menuItemStyle}" href="https://t.me/share/url?url=${encUrl}&text=${encText}" target="_blank" rel="noopener noreferrer">✈️ Telegram</a>
            <a style="${menuItemStyle}" href="https://www.linkedin.com/sharing/share-offsite/?url=${encUrl}" target="_blank" rel="noopener noreferrer">💼 LinkedIn</a>
            <div style="border-top:1px solid var(--border);margin:0.25rem 0;"></div>
            <button type="button" style="${menuItemStyle}font-weight:600;" data-share-png="${escapeHtml(story.event_id)}">🖼️ Download Card (4:5)</button>
          </div>
        </div>
      </div>
      <h2>${escapeHtml(story.headline)}</h2>
      ${mediaHtml}

      <div class="section-label">Consensus Brief</div>
      <ul class="consensus-list">${consensusHtml}</ul>

      ${divergencesHtml}
      ${timelineHtml}

      <div class="section-label">Reporting Across Outlets</div>
      <div class="source-stack">${sourcesHtml}</div>

      ${tagsHtml ? `<div class="card-tags">${tagsHtml}</div>` : ""}
    </article>
  `;
}

function renderFeed() {
  const feedEl = document.getElementById("storyFeed");
  const bannerEl = document.getElementById("statusBanner");
  const aboutEl = document.getElementById("aboutPage");

  if (state.activeSection === "about") {
    feedEl.classList.add("hidden");
    bannerEl.classList.add("hidden");
    document.getElementById("inFocusStrip").classList.add("hidden");
    document.getElementById("archiveHeader").classList.add("hidden");
    document.getElementById("archiveKeywordsBar").classList.add("hidden");
    aboutEl.classList.remove("hidden");
    renderAboutPage();
    return;
  }

  aboutEl.classList.add("hidden");
  feedEl.classList.remove("hidden");

  const filtered = getFilteredStories();
  renderInFocusStrip();
  renderArchiveHeaderAndKeywords();
  renderLeftRail(filtered);
  renderRightRail(filtered);

  const html = filtered.map(renderStoryCard).filter(Boolean).join("");
  if (!html) {
    feedEl.innerHTML = "";
    bannerEl.textContent =
      state.activeSection === "archive"
        ? "No past stories in the archive yet — today's stories will move here once newer editions replace them."
        : "No matching stories in this desk (try switching to All or clearing filters).";
    bannerEl.classList.remove("hidden");
  } else {
    bannerEl.classList.add("hidden");
    feedEl.innerHTML = html;
  }
}

async function loadCurrentShard() {
  if (state.activeSection === "about") {
    renderFeed();
    return;
  }

  const bannerEl = document.getElementById("statusBanner");
  bannerEl.textContent = "Loading verified edition...";
  bannerEl.classList.remove("hidden");

  const isArchive = state.activeSection === "archive";
  const latestEndpoint = `./data/${state.lang}/latest.json`;
  const endpoint = isArchive
    ? `./data/${state.lang}/archive/${state.archiveMonth}.json`
    : latestEndpoint;

  try {
    if (isArchive && state.liveEventIds.size === 0) {
      const liveResp = await fetch(latestEndpoint, { cache: "no-store" }).catch(() => null);
      if (liveResp && liveResp.ok) {
        const liveData = await liveResp.json();
        state.liveEventIds = new Set((liveData.stories || []).map((s) => s.event_id));
      }
    }

    const resp = await fetch(endpoint, { cache: "no-store" });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();

    state.stories = isArchive ? data.archived_stories || [] : data.stories || [];
    state.topKeywords = isArchive ? data.top_keywords || [] : [];

    if (!isArchive) {
      state.liveEventIds = new Set(state.stories.map((s) => s.event_id));
    }

    renderFeed();

    if (window.location.hash.startsWith("#story-")) {
      const target = document.getElementById(window.location.hash.slice(1));
      if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  } catch (err) {
    document.getElementById("storyFeed").innerHTML = "";
    bannerEl.textContent = `Could not load ${endpoint} (${err.message}).`;
    bannerEl.classList.remove("hidden");
  }
}

function mountBackToTopButton() {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.textContent = "↑ Top";
  btn.setAttribute("aria-label", "Back to top");
  Object.assign(btn.style, {
    position: "fixed",
    right: "16px",
    bottom: "18px",
    zIndex: "999",
    padding: "0.45rem 0.75rem",
    borderRadius: "999px",
    border: "1px solid var(--border)",
    background: "var(--surface)",
    color: "var(--ink)",
    fontWeight: "700",
    fontSize: "0.82rem",
    boxShadow: "0 4px 12px rgba(0,0,0,0.14)",
    cursor: "pointer",
    display: "none",
  });
  btn.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));
  document.body.appendChild(btn);

  window.addEventListener(
    "scroll",
    () => {
      btn.style.display = window.scrollY > 500 ? "block" : "none";
    },
    { passive: true }
  );
}

function bindEvents() {
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".share-menu-wrap")) closeAllShareMenus();
  });

  document.getElementById("themeSelect").addEventListener("change", (e) => {
    state.theme = e.target.value;
    savePreferences();
    applyThemeAndDirection();
  });

  document.getElementById("languageSelect").addEventListener("change", (e) => {
    state.lang = e.target.value;
    state.activeKeyword = "";
    state.activeFocusEventId = "";
    state.liveEventIds = new Set();
    savePreferences();
    applyThemeAndDirection();
    renderDailyQuote();
    renderPriorityModal();
    loadCurrentShard();
  });

  document.getElementById("sectionTabs").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-section]");
    if (!btn) return;
    const prevWasArchive = state.activeSection === "archive";
    const nextIsArchive = btn.dataset.section === "archive";

    state.activeSection = btn.dataset.section;
    state.activeKeyword = "";
    state.activeFocusEventId = "";
    renderSectionTabs();

    if (prevWasArchive !== nextIsArchive && state.activeSection !== "about") {
      loadCurrentShard();
    } else {
      renderFeed();
    }
  });

  document.getElementById("inFocusStrip").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-focus-id]");
    if (!btn) return;
    const id = btn.dataset.focusId;
    state.activeFocusEventId = state.activeFocusEventId === id ? "" : id;
    renderFeed();
  });

  document.getElementById("searchInput").addEventListener("input", (e) => {
    state.searchQuery = e.target.value;
    renderFeed();
  });

  document.getElementById("toggleRailMobileBtn").addEventListener("click", () => {
    state.hideRailMobile = !state.hideRailMobile;
    savePreferences();
    applyThemeAndDirection();
  });

  document.getElementById("archiveKeywordsBar").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-kw]");
    if (!btn) return;
    state.activeKeyword = btn.dataset.kw;
    renderFeed();
  });

  document.getElementById("leftRail").addEventListener("click", (e) => {
    const geoBtn = e.target.closest("button[data-geo]");
    if (geoBtn) {
      state.trendGeo = geoBtn.dataset.geo;
      savePreferences();
      renderLeftRail(getFilteredStories());
      return;
    }
    const kwBtn = e.target.closest("button[data-rail-kw]");
    if (kwBtn) {
      state.activeKeyword = kwBtn.dataset.railKw;
      renderFeed();
    }
  });

  document.getElementById("rightRail").addEventListener("click", (e) => {
    const nextBtn = e.target.closest("button[data-league-next]");
    if (nextBtn) {
      state.activeLeagueIndex += 1;
      renderRightRail(getFilteredStories());
      return;
    }
    const leagueBtn = e.target.closest("button[data-league-focus]");
    if (leagueBtn) {
      const code = leagueBtn.dataset.leagueFocus;
      const boards = Object.keys(state.rails?.sports_scoreboards || {});
      const idx = boards.indexOf(code);
      if (idx >= 0) {
        state.activeLeagueIndex = idx;
        renderRightRail(getFilteredStories());
      }
    }
  });

  document.getElementById("storyFeed").addEventListener("click", (e) => {
    const toggleBtn = e.target.closest("button[data-share-toggle]");
    if (toggleBtn) {
      e.stopPropagation();
      const menu = toggleBtn.parentElement.querySelector(".share-dropdown-menu");
      const wasHidden = menu.classList.contains("hidden");
      closeAllShareMenus();
      if (wasHidden) {
        const rect = toggleBtn.getBoundingClientRect();
        if (rect.left < window.innerWidth / 2) {
          menu.style.left = "0";
          menu.style.right = "auto";
        } else {
          menu.style.right = "0";
          menu.style.left = "auto";
        }
        menu.classList.remove("hidden");
      }
      return;
    }

    const copyBtn = e.target.closest("button[data-share-copy]");
    if (copyBtn) {
      const url = copyBtn.dataset.shareCopy;
      if (navigator.clipboard) navigator.clipboard.writeText(url).catch(() => {});
      copyBtn.textContent = "✓ Link Copied";
      setTimeout(() => {
        copyBtn.textContent = "🔗 Copy link";
        closeAllShareMenus();
      }, 1200);
      return;
    }

    const pngBtn = e.target.closest("button[data-share-png]");
    if (pngBtn) {
      downloadPortraitShareCard(pngBtn.dataset.sharePng, pngBtn);
      return;
    }

    const kwBtn = e.target.closest("button[data-card-kw]");
    if (kwBtn) {
      state.activeKeyword = kwBtn.dataset.cardKw;
      renderFeed();
    }
  });

  document.getElementById("aboutPage").addEventListener("click", (e) => {
    if (e.target.id === "nextPromoBtn") {
      state.promoSlideIndex += 1;
      renderAboutPage();
    }
  });

  const modal = document.getElementById("sourcesModalBackdrop");
  const openModal = () => {
    renderPriorityModal();
    modal.classList.remove("hidden");
  };
  const closeModal = () => modal.classList.add("hidden");

  document.getElementById("priorityToggleBtn").addEventListener("click", openModal);
  document.getElementById("closeDrawerBtn").addEventListener("click", closeModal);
  modal.addEventListener("click", (e) => {
    if (e.target === modal) closeModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeModal();
      closeAllShareMenus();
    }
  });

  document.getElementById("sourceSearchInput").addEventListener("input", (e) => {
    state.sourceSearchQuery = e.target.value;
    renderPriorityModal();
  });

  document.getElementById("resetPriorityBtn").addEventListener("click", () => {
    state.sourcePriority = [...state.meta.default_source_priority];
    const curated = new Set(state.meta.curated_default_sources || []);
    state.mutedSources = new Set(
      (state.meta.default_source_priority || []).filter((sid) => !curated.has(sid))
    );
    state.sourceSearchQuery = "";
    document.getElementById("sourceSearchInput").value = "";
    savePreferences();
    renderPriorityModal();
    renderFeed();
  });

  document.getElementById("priorityList").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const { action, sid } = btn.dataset;
    const idx = state.sourcePriority.indexOf(sid);
    if (idx === -1) return;

    if (action === "up" && idx > 0) {
      [state.sourcePriority[idx - 1], state.sourcePriority[idx]] = [
        state.sourcePriority[idx],
        state.sourcePriority[idx - 1],
      ];
    } else if (action === "down" && idx < state.sourcePriority.length - 1) {
      [state.sourcePriority[idx + 1], state.sourcePriority[idx]] = [
        state.sourcePriority[idx],
        state.sourcePriority[idx + 1],
      ];
    } else if (action === "mute") {
      if (state.mutedSources.has(sid)) state.mutedSources.delete(sid);
      else state.mutedSources.add(sid);
    }

    savePreferences();
    renderPriorityModal();
    renderFeed();
  });

  // Independent 60-second live poll for scores, trends, and edge geo
  setInterval(() => fetchLiveRails(false), 60000);

  // Rotate leagues every 25s
  setInterval(() => {
    if (state.rails?.sports_scoreboards && state.activeSection !== "about") {
      state.activeLeagueIndex += 1;
      renderRightRail(getFilteredStories());
    }
  }, 25000);

  // Rotate AtrangiLabs promo card on About tab
  setInterval(() => {
    if (state.activeSection === "about") {
      state.promoSlideIndex += 1;
      renderAboutPage();
    }
  }, 8000);
}

async function init() {
  startLiveClock();
  mountBackToTopButton();

  const [metaResp] = await Promise.all([
    fetch("./data/meta.json", { cache: "no-store" }),
    fetchLiveRails(true),
  ]);

  state.meta = await metaResp.json();

  const updated = new Date(state.meta.generated_at).toLocaleTimeString([], {
    hour: "numeric",
    minute: "2-digit",
  });
  document.getElementById("lastUpdated").textContent = `Updated ${updated}`;

  loadPreferences(state.meta);
  applyThemeAndDirection();
  renderDailyQuote();
  populateLanguageSelector();
  renderSectionTabs();
  renderPriorityModal();
  bindEvents();
  await loadCurrentShard();
}

init();