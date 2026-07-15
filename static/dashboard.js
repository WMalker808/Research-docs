"use strict";

// Stable audience -> categorical slot. Colour follows the entity, never its
// rank, so a window change never repaints the survivors. Known editions get a
// fixed slot; anything new is appended deterministically (alphabetical).
const KNOWN_ORDER = ["global", "uk", "us", "au", "international"];
const SVGNS = "http://www.w3.org/2000/svg";

const $ = (sel) => document.querySelector(sel);
const root = () => $("#root");

function slotFor(slug, allSlugs) {
  const known = KNOWN_ORDER.indexOf(slug);
  if (known !== -1) return (known % 8) + 1;
  const extras = allSlugs.filter((s) => !KNOWN_ORDER.includes(s)).sort();
  return ((KNOWN_ORDER.length + extras.indexOf(slug)) % 8) + 1;
}
function colorVar(slot) {
  return `var(--series-${slot})`;
}
function fmt(n) {
  return (n ?? 0).toLocaleString();
}
function pct(n) {
  const v = Math.round((n ?? 0) * 10) / 10;
  return (Number.isInteger(v) ? v.toFixed(0) : v.toFixed(1)) + "%";
}
function el(tag, attrs = {}, kids = []) {
  const node = document.createElementNS(
    tag === "svg" || tag in SVG_TAGS ? SVGNS : "http://www.w3.org/1999/xhtml",
    tag,
  );
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "text") node.textContent = v;
    else if (v != null) node.setAttribute(k, v);
  }
  for (const kid of [].concat(kids)) if (kid) node.appendChild(kid);
  return node;
}
const SVG_TAGS = {
  svg: 1, g: 1, rect: 1, line: 1, path: 1, circle: 1, text: 1, polyline: 1,
};

function card(cls, titleText, subText) {
  const c = el("div", { class: `card ${cls}` });
  if (titleText) c.appendChild(el("h2", { text: titleText }));
  if (subText) c.appendChild(el("p", { class: "sub", text: subText }));
  return c;
}

// ---- tooltip ---------------------------------------------------------------
const tip = $("#tip");
function showTip(html, x, y) {
  tip.innerHTML = html;
  tip.style.opacity = "1";
  const pad = 14;
  let left = x + pad;
  let top = y + pad;
  const r = tip.getBoundingClientRect();
  if (left + r.width > window.innerWidth) left = x - r.width - pad;
  if (top + r.height > window.innerHeight) top = y - r.height - pad;
  tip.style.left = `${left}px`;
  tip.style.top = `${top}px`;
}
function hideTip() {
  tip.style.opacity = "0";
}

// ---- coverage (headline) ---------------------------------------------------
function renderCoverage(cov) {
  const c = card("col-5", null, null);
  c.appendChild(el("div", { class: "hero-label", text: "Content with an audience tag" }));
  const hero = el("div", { class: "hero" });
  hero.appendChild(el("span", { class: "num", text: pct(cov.coverage_pct) }));
  hero.appendChild(el("span", { class: "unit", text: "covered" }));
  c.appendChild(hero);

  // 100% stacked bar: covered vs not set (2px surface gap between segments).
  const bar = el("div", { class: "covbar" });
  const cw = Math.max(0, Math.min(100, cov.coverage_pct));
  const covered = document.createElement("span");
  covered.className = "seg-c";
  covered.style.width = `${cw}%`;
  covered.title = `Tagged: ${fmt(cov.tagged)} (${pct(cov.coverage_pct)})`;
  const notset = document.createElement("span");
  notset.className = "seg-u";
  notset.style.width = `${100 - cw}%`;
  notset.title = `No audience tag: ${fmt(cov.untagged)} (${pct(cov.untagged_pct)})`;
  bar.appendChild(covered);
  bar.appendChild(notset);
  c.appendChild(bar);

  const legend = el("div", { class: "legend-row" });
  legend.innerHTML =
    `<span><span class="swatch" style="background:var(--covered)"></span>Tagged &middot; ${fmt(cov.tagged)}</span>` +
    `<span><span class="swatch" style="background:var(--untagged)"></span>No tag set &middot; ${fmt(cov.untagged)} (${pct(cov.untagged_pct)})</span>`;
  c.appendChild(legend);
  return c;
}

function renderTiles(cov) {
  const c = card("col-7", "At a glance", "Counts within the selected window");
  const tiles = el("div", { class: "tiles" });
  const mk = (k, v) => {
    const t = el("div", { class: "tile" });
    t.appendChild(el("div", { class: "k", text: k }));
    t.appendChild(el("div", { class: "v", text: v }));
    return t;
  };
  tiles.appendChild(mk("Total content", fmt(cov.total_content)));
  tiles.appendChild(mk("Tagged", fmt(cov.tagged)));
  tiles.appendChild(mk("No tag set", fmt(cov.untagged)));
  c.appendChild(tiles);
  c.appendChild(
    el("p", {
      class: "note",
      text:
        "‘Total content’ is every piece published in the window; ‘tagged’ carries any tracking/audience/* tag.",
    }),
  );
  return c;
}

// ---- audience mix (within tagged) -----------------------------------------
function renderMix(audiences, allSlugs) {
  const c = card("col-6", "Audience split", "Share of tagged content by intended audience");
  const rows = audiences
    .filter((a) => a.window_count > 0)
    .sort((a, b) => b.window_count - a.window_count);
  if (!rows.length) {
    c.appendChild(el("div", { class: "empty", text: "No tagged content in this window." }));
    return c;
  }
  const W = 640, rowH = 34, padL = 120, padR = 56, top = 6;
  const H = top + rows.length * rowH + 6;
  const max = Math.max(...rows.map((r) => r.window_count), 1);
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img" });
  rows.forEach((a, i) => {
    const slot = slotFor(a.slug, allSlugs);
    const y = top + i * rowH;
    const bw = ((W - padL - padR) * a.window_count) / max;
    svg.appendChild(el("text", { class: "bar-lab", x: padL - 10, y: y + rowH / 2 + 4, "text-anchor": "end", text: a.label }));
    const rect = el("rect", {
      x: padL, y: y + 6, width: Math.max(bw, 2), height: rowH - 14, rx: 4,
      fill: colorVar(slot),
    });
    rect.addEventListener("mousemove", (e) =>
      showTip(
        `<div class="tt-row"><span class="swatch" style="background:${colorVar(slot)}"></span>${a.label}<b>${fmt(a.window_count)}</b></div>` +
        `<div class="tt-date">${pct(a.share_pct)} of tagged &middot; ${fmt(a.total)} all-time</div>`,
        e.clientX, e.clientY,
      ),
    );
    rect.addEventListener("mouseleave", hideTip);
    svg.appendChild(rect);
    svg.appendChild(el("text", {
      class: "bar-val", x: padL + Math.max(bw, 2) + 8, y: y + rowH / 2 + 4,
      text: `${fmt(a.window_count)} · ${pct(a.share_pct)}`,
    }));
  });
  c.appendChild(svg);
  return c;
}

// ---- trend (lines) ---------------------------------------------------------
function renderTrend(payload, allSlugs) {
  const { day_axis: axis, audiences } = payload;
  const c = card("col-6", "Adoption over time", "Pieces tagged per day, by audience (sampled)");
  const series = audiences.filter((a) => a.series.some((v) => v > 0));
  if (!series.length) {
    c.appendChild(el("div", { class: "empty", text: "No tagged content to trend in this window." }));
    return c;
  }
  const W = 640, H = 240, padL = 34, padR = 12, padT = 12, padB = 26;
  const n = axis.length;
  const maxY = Math.max(1, ...series.flatMap((s) => s.series));
  const x = (i) => padL + ((W - padL - padR) * i) / Math.max(1, n - 1);
  const y = (v) => padT + (H - padT - padB) * (1 - v / maxY);
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img" });

  // gridlines + y ticks (cap at maxY so small ranges don't repeat labels)
  const ticks = Math.max(1, Math.min(4, maxY));
  for (let t = 0; t <= ticks; t++) {
    const val = Math.round((maxY * t) / ticks);
    const gy = y(val);
    svg.appendChild(el("line", { class: "grid-line", x1: padL, y1: gy, x2: W - padR, y2: gy }));
    svg.appendChild(el("text", { class: "axis", x: padL - 6, y: gy + 3, "text-anchor": "end", text: String(val) }, []));
  }
  // x labels (~6)
  const step = Math.max(1, Math.round(n / 6));
  for (let i = 0; i < n; i += step) {
    const d = new Date(axis[i] + "T00:00:00Z");
    const lab = d.toLocaleDateString(undefined, { day: "numeric", month: "short", timeZone: "UTC" });
    svg.appendChild(el("text", { class: "axis", x: x(i), y: H - 8, "text-anchor": "middle", text: lab }));
  }
  svg.appendChild(el("line", { class: "baseline", x1: padL, y1: y(0), x2: W - padR, y2: y(0) }));

  series.forEach((a) => {
    const slot = slotFor(a.slug, allSlugs);
    const pts = a.series.map((v, i) => `${x(i)},${y(v)}`).join(" ");
    svg.appendChild(el("polyline", { class: "line", points: pts, stroke: colorVar(slot) }));
  });

  // hover crosshair
  const crosshair = el("line", { class: "grid-line", x1: 0, y1: padT, x2: 0, y2: y(0), opacity: 0 });
  crosshair.style.stroke = "var(--baseline)";
  svg.appendChild(crosshair);
  const overlay = el("rect", { x: padL, y: padT, width: W - padL - padR, height: H - padT - padB, fill: "transparent" });
  overlay.addEventListener("mousemove", (e) => {
    const rect = svg.getBoundingClientRect();
    const relX = ((e.clientX - rect.left) / rect.width) * W;
    let i = Math.round(((relX - padL) / (W - padL - padR)) * (n - 1));
    i = Math.max(0, Math.min(n - 1, i));
    crosshair.setAttribute("x1", x(i));
    crosshair.setAttribute("x2", x(i));
    crosshair.setAttribute("opacity", 1);
    const rowsHtml = series
      .map((a) => {
        const slot = slotFor(a.slug, allSlugs);
        return `<div class="tt-row"><span class="swatch" style="background:${colorVar(slot)}"></span>${a.label}<b>${fmt(a.series[i])}</b></div>`;
      })
      .join("");
    showTip(`<div class="tt-date">${axis[i]}</div>${rowsHtml}`, e.clientX, e.clientY);
  });
  overlay.addEventListener("mouseleave", () => {
    crosshair.setAttribute("opacity", 0);
    hideTip();
  });
  svg.appendChild(overlay);

  c.appendChild(svg);
  // legend (always present for >=2 series)
  const legend = el("div", { class: "legend-row" });
  legend.style.marginTop = "0.7rem";
  legend.innerHTML = series
    .map((a) => `<span><span class="swatch" style="background:${colorVar(slotFor(a.slug, allSlugs))}"></span>${a.label}</span>`)
    .join("");
  c.appendChild(legend);
  if (series.some((a) => a.sample_capped)) {
    c.appendChild(el("p", { class: "note", text: "Trend is based on a sampled slice of very high-volume tags; headline counts above are exact." }));
  }
  return c;
}

// ---- sections --------------------------------------------------------------
function renderSections(audiences) {
  const merged = new Map();
  for (const a of audiences) {
    for (const s of a.by_section) merged.set(s.section, (merged.get(s.section) || 0) + s.count);
  }
  const c = card("col-7", "Where it’s being used", "Top sections among tagged content (sampled)");
  const rows = [...merged.entries()].map(([section, count]) => ({ section, count }))
    .sort((a, b) => b.count - a.count).slice(0, 8);
  if (!rows.length) {
    c.appendChild(el("div", { class: "empty", text: "No sections to show yet." }));
    return c;
  }
  const W = 640, rowH = 30, padL = 150, padR = 40, top = 6;
  const H = top + rows.length * rowH + 6;
  const max = Math.max(...rows.map((r) => r.count), 1);
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img" });
  rows.forEach((r, i) => {
    const y = top + i * rowH;
    const bw = ((W - padL - padR) * r.count) / max;
    svg.appendChild(el("text", { class: "bar-lab", x: padL - 10, y: y + rowH / 2 + 4, "text-anchor": "end", text: r.section }));
    svg.appendChild(el("rect", { x: padL, y: y + 5, width: Math.max(bw, 2), height: rowH - 12, rx: 4, fill: "var(--covered)" }));
    svg.appendChild(el("text", { class: "bar-val", x: padL + Math.max(bw, 2) + 8, y: y + rowH / 2 + 4, text: fmt(r.count) }));
  });
  c.appendChild(svg);
  return c;
}

// ---- recent ----------------------------------------------------------------
function renderRecent(audiences, allSlugs) {
  const c = card("col-5", "Recent tagged pieces", "Newest content carrying an audience tag");
  const items = [];
  for (const a of audiences) {
    for (const it of a.recent) items.push({ ...it, audience: a.label, slot: slotFor(a.slug, allSlugs) });
  }
  items.sort((x, y) => (y.published || "").localeCompare(x.published || ""));
  const rows = items.slice(0, 12);
  if (!rows.length) {
    c.appendChild(el("div", { class: "empty", text: "Nothing tagged yet in this window." }));
    return c;
  }
  const table = document.createElement("table");
  table.innerHTML = "<thead><tr><th>Date</th><th>Headline</th><th>Audience</th></tr></thead>";
  const tb = document.createElement("tbody");
  for (const it of rows) {
    const tr = document.createElement("tr");
    const d = it.published ? new Date(it.published) : null;
    const dstr = d ? d.toLocaleDateString(undefined, { day: "numeric", month: "short" }) : "—";
    tr.innerHTML =
      `<td class="date">${dstr}</td>` +
      `<td><a href="${it.url}" target="_blank" rel="noopener">${escapeHtml(it.title)}</a>` +
      `<div style="color:var(--muted);font-size:0.75rem">${escapeHtml(it.section)}</div></td>` +
      `<td><span class="chip"><span class="dot" style="background:${colorVar(it.slot)}"></span>${escapeHtml(it.audience)}</span></td>`;
    tb.appendChild(tr);
  }
  table.appendChild(tb);
  c.appendChild(table);
  return c;
}

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (ch) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]),
  );
}

// ---- orchestration ---------------------------------------------------------
function render(payload) {
  const r = root();
  r.innerHTML = "";
  const allSlugs = payload.audiences.map((a) => a.slug);

  r.appendChild(renderCoverage(payload.coverage));
  r.appendChild(renderTiles(payload.coverage));
  r.appendChild(renderMix(payload.audiences, allSlugs));
  r.appendChild(renderTrend(payload, allSlugs));
  r.appendChild(renderSections(payload.audiences));
  r.appendChild(renderRecent(payload.audiences, allSlugs));

  const when = new Date(payload.generated_at);
  $("#updated").textContent =
    `Window: last ${payload.window_days} days · generated ${when.toLocaleString()}`;
}

function showBanner(msg) {
  const r = root();
  r.innerHTML = "";
  const b = el("div", { class: "banner", text: msg });
  r.appendChild(b);
}

async function load() {
  const win = $("#window").value;
  root().innerHTML = `<div class="empty col-12">Loading usage…</div>`;
  $("#updated").textContent = "";
  try {
    const resp = await fetch(`/api/usage?window=${encodeURIComponent(win)}`);
    if (!resp.ok) {
      const detail = await resp.json().catch(() => ({}));
      throw new Error(detail.detail || `Request failed (${resp.status})`);
    }
    render(await resp.json());
  } catch (err) {
    showBanner(`Could not load usage data: ${err.message}`);
  }
}

$("#window").addEventListener("change", load);
$("#refresh").addEventListener("click", load);
load();
