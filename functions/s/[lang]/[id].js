// functions/s/[lang]/[id].js
// Dynamic Open Graph preview route for WhatsApp, X, Reddit, and Telegram.

function esc(str = "") {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export async function onRequestGet(context) {
  const { lang = "en", id = "" } = context.params;
  const origin = new URL(context.request.url).origin;
  const defaultLogo = `${origin}/assets/broadsheet-logo.png`;

  let title = "Broadsheet Brief — The news, cross-examined.";
  let description = "Multi-source verified news with corroborated facts, verbatim quotes, and zero paywalls.";
  let image = defaultLogo;

  try {
    const shardUrl = new URL(`/data/${lang}/latest.json`, origin);
    const resp = await context.env.ASSETS.fetch(shardUrl);
    if (resp.ok) {
      const data = await resp.json();
      const story = (data.stories || []).find((s) => s.event_id === id);
      if (story) {
        title = story.headline;
        const firstPoint = story.consensus_brief?.[0]?.text || "";
        const srcCount = (story.sources || []).length;
        description = firstPoint
          ? `${firstPoint.slice(0, 140)}${firstPoint.length > 140 ? "…" : ""} (${srcCount} sources)`
          : `${srcCount} sources verified on Broadsheet Brief.`;
        if (story.image_url && story.image_url.startsWith("http")) {
          image = story.image_url;
        }
      }
    }
  } catch {
    // Fall back to default Broadsheet Brief metadata
  }

  const targetUrl = `${origin}/#story-${encodeURIComponent(id)}`;
  const html = `<!doctype html>
<html lang="${esc(lang)}">
<head>
  <meta charset="utf-8" />
  <title>${esc(title)}</title>
  <link rel="icon" href="${esc(defaultLogo)}" />
  <meta name="description" content="${esc(description)}" />
  <meta property="og:type" content="article" />
  <meta property="og:site_name" content="Broadsheet Brief" />
  <meta property="og:title" content="${esc(title)}" />
  <meta property="og:description" content="${esc(description)}" />
  <meta property="og:image" content="${esc(image)}" />
  <meta property="og:url" content="${esc(context.request.url)}" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="${esc(title)}" />
  <meta name="twitter:description" content="${esc(description)}" />
  <meta name="twitter:image" content="${esc(image)}" />
  <meta http-equiv="refresh" content="0;url=${esc(targetUrl)}" />
</head>
<body>
  <script>window.location.replace(${JSON.stringify(targetUrl)});</script>
  <p>Opening story on <a href="${esc(targetUrl)}">Broadsheet Brief</a>...</p>
</body>
</html>`;

  return new Response(html, {
    status: 200,
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "public, max-age=300",
    },
  });
}