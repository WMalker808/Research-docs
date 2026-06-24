// Frontend controller: drives the generate → preview → download flow.

const form = document.getElementById("gen-form");
const urlInput = document.getElementById("url");
const goBtn = document.getElementById("go");
const statusEl = document.getElementById("status");
const frame = document.getElementById("card-frame");
const placeholder = document.getElementById("placeholder");
const downloadBtn = document.getElementById("download");
const workingEl = document.getElementById("working");

let currentSpec = null;

// The card iframe is authored at 1080px; scale it to fit the square stage.
function fitFrame() {
  const stage = frame.parentElement;
  const scale = stage.clientWidth / 1080;
  frame.style.transform = `scale(${scale})`;
}
window.addEventListener("resize", fitFrame);

function setStatus(msg, isError = false) {
  statusEl.textContent = msg;
  statusEl.classList.toggle("error", isError);
}

function dl(list) {
  // Build a <dl> from {label: value} pairs, skipping empties.
  const dlEl = document.createElement("dl");
  for (const [k, v] of list) {
    if (v === null || v === undefined || v === "") continue;
    const dt = document.createElement("dt");
    dt.textContent = k;
    const dd = document.createElement("dd");
    dd.textContent = Array.isArray(v) ? v.join(" · ") : v;
    dlEl.append(dt, dd);
  }
  return dlEl;
}

function renderWorking(working) {
  const ex = working.extractor;
  const ed = working.editor;
  const art = working.art_director;

  const exEl = document.getElementById("w-extractor");
  exEl.replaceChildren(
    dl([
      ["Pillar", ex.pillar_name],
      ["Key points", ex.key_points],
      ["Pull quote", ex.pull_quote],
    ])
  );

  const edEl = document.getElementById("w-editor");
  edEl.replaceChildren(
    dl([
      ["Kicker", ed.kicker],
      ["Headline", ed.headline],
      ["Standfirst", ed.standfirst],
      ["Emphasis", ed.emphasis_word],
    ])
  );

  const artEl = document.getElementById("w-art");
  artEl.replaceChildren(
    dl([
      ["Pillar", art.pillar],
      ["Layout", art.layout],
      ["Palette", `${art.background} / ${art.text_color} / ${art.accent_color}`],
      ["Rationale", art.rationale],
    ])
  );

  workingEl.hidden = false;
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const url = urlInput.value.trim();
  if (!url) return;

  goBtn.disabled = true;
  downloadBtn.disabled = true;
  setStatus("Reading the article and running the three agents… (this takes a few seconds)");

  try {
    const res = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });

    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `Request failed (${res.status})`);
    }

    const data = await res.json();
    currentSpec = data.spec;

    frame.srcdoc = data.html;
    placeholder.style.display = "none";
    fitFrame();
    renderWorking(data.working);

    setStatus("Card ready.");
    downloadBtn.disabled = false;
  } catch (err) {
    setStatus(err.message, true);
  } finally {
    goBtn.disabled = false;
  }
});

downloadBtn.addEventListener("click", async () => {
  if (!currentSpec) return;
  downloadBtn.disabled = true;
  const original = downloadBtn.textContent;
  downloadBtn.textContent = "Rendering PNG…";

  try {
    const res = await fetch("/api/render", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(currentSpec),
    });
    if (!res.ok) throw new Error(`Render failed (${res.status})`);

    const blob = await res.blob();
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = "guardian-card.png";
    link.click();
    URL.revokeObjectURL(link.href);
  } catch (err) {
    setStatus(err.message, true);
  } finally {
    downloadBtn.textContent = original;
    downloadBtn.disabled = false;
  }
});
