"use strict";

/* Lavalink Regulatory — dashboard SPA. Same architecture as spectmap's
   app.js: one state object, fetch() against /api/*, no framework. */

const state = {
  status: null,
  asOf: null,
  manifest: null,
  qa: null,
  plans: null,
  map: null,
  layers: { baseline: null, wave: null, subs: null },
  polling: null,
};

const $ = (id) => document.getElementById(id);

const TIER_STYLE = {
  baseline: { color: "#1f6feb", weight: 1.5, fillOpacity: 0.18 },
  wave: { color: "#bf3989", weight: 1.5, fillOpacity: 0.22 },
};

function toast(message, isError = false) {
  const el = $("toast");
  el.textContent = message;
  el.className = "show" + (isError ? " err" : "");
  clearTimeout(el._t);
  el._t = setTimeout(() => { el.className = ""; }, 4000);
}

async function api(path, options, retried = false) {
  const opts = options ? { ...options } : {};
  const token = localStorage.getItem("regulatory-token");
  if (token) opts.headers = { ...(opts.headers || {}), "X-Api-Token": token };
  const response = await fetch(path, opts);
  const body = await response.json().catch(() => ({}));
  if (response.status === 401 && !retried) {
    // State-changing endpoints require the shared-secret token (server
    // config api_token / REGULATORY_TOKEN on the droplet). Ask once.
    const entered = prompt("API token required (see ~/.config/regulatory/env on ops):");
    if (entered) {
      localStorage.setItem("regulatory-token", entered.trim());
      return api(path, options, true);
    }
  }
  if (!response.ok) throw new Error(body.error || `${response.status} on ${path}`);
  return body;
}

/* ---- status & sidebar ------------------------------------------------ */

async function loadStatus() {
  const status = await api("/api/status");
  state.status = status;
  state.asOf = status.cycle.as_of;

  $("subtitle").textContent =
    `BDC + Form 477 · cycle ${status.cycle.as_of} → due ${status.cycle.due}`;

  const days = $("stat-days");
  days.textContent = status.cycle.days_left;
  days.className = status.cycle.days_left <= 7 ? "due-now"
    : status.cycle.days_left <= 21 ? "due-soon" : "";

  const banner = $("cycle-banner");
  const ready = [];
  if (!status.provider_ready) ready.push("provider FRN/ID missing in config");
  if (!status.engineer_ready) ready.push("certifying engineer missing in config");
  banner.innerHTML =
    `Filing cycle <b>${status.cycle.as_of}</b> due <b>${status.cycle.due}</b>` +
    ` · sources: ${status.sources.crm} / ${status.sources.spectmap}` +
    (status.compiled ? ` · compiled ${status.generated_at}` : " · <b>not compiled</b>") +
    (ready.length ? `<br>⚠ ${ready.join("; ")}` : "");

  $("deadlines").innerHTML = status.deadlines.map((d) =>
    `<div class="deadline${d.compiled ? " compiled" : ""}">
       <span class="name">${d.name}</span>
       <span class="due">${d.due} · ${d.days_left}d</span></div>`).join("");

  if (status.compiled) {
    await Promise.all([loadManifest(), loadQa(), loadMapLayers()]);
  } else {
    $("stat-subs").textContent = "–";
    $("stat-area").textContent = "–";
    $("stat-qa").textContent = "–";
    $("artifacts").innerHTML =
      '<p class="panel-note">No bundle for this cycle yet — hit Compile.</p>';
    $("qa").innerHTML =
      '<p class="panel-note">QA report appears after the first compile.</p>';
  }
  await loadChecklist();
}

async function loadManifest() {
  try {
    state.manifest = await api(`/api/filings/${state.asOf}/manifest`);
  } catch { state.manifest = null; return; }
  const subsFile = state.manifest.files.find((f) => f.name === "input_subscribers.json");
  if (subsFile) {
    const subs = await api(`/api/filings/${state.asOf}/file/input_subscribers.json`);
    $("stat-subs").textContent = subs.count;
  }
  let area = 0;
  for (const tier of ["baseline", "wave"]) {
    try {
      const fc = await api(`/api/coverage/${state.asOf}/${tier}`);
      area += fc.features[0].properties.area_km2 || 0;
    } catch { /* tier not filed */ }
  }
  $("stat-area").textContent = area ? area.toFixed(1) : "–";

  $("artifacts").innerHTML =
    `<div class="panel-head">Bundle ${state.asOf} · ${state.manifest.generated_at}</div>` +
    state.manifest.files.map((f) =>
      `<div class="artifact">📄
         <a href="/api/filings/${state.asOf}/file/${f.name}?dl=1">${f.name}</a>
         <span class="size">${(f.bytes / 1024).toFixed(1)} KiB</span></div>`).join("");
}

function crmLink(clientId) {
  // Deep link to the client's profile in the UISP CRM admin UI.
  const base = state.status && state.status.crm_url;
  if (!base) return `client ${clientId}`;
  return `<a class="crm-link" href="${base}/crm/client/${clientId}"
             target="_blank" rel="noopener">client ${clientId} ↗</a>`;
}

async function recheckQa(button) {
  if (button) { button.disabled = true; button.textContent = "re-checking…"; }
  try {
    const result = await api(`/api/qa/${state.asOf}/recheck`, { method: "POST" });
    const flags = Object.values(result.qa).reduce((a, b) => a + b, 0);
    toast(result.clean
      ? `Re-check clean ✓ — ${result.subscribers} subscribers, all findings resolved`
      : `Re-check: ${flags} finding(s) remain — ${result.subscribers} subscribers`);
    await loadStatus();
  } catch (err) {
    toast(err.message, true);
    if (button) { button.disabled = false; button.textContent = "Re-check"; }
  }
}

function renderQaAlert(flags) {
  const alert = $("qa-alert");
  if (!flags) { alert.hidden = true; return; }
  alert.hidden = false;
  alert.innerHTML =
    `⚠️ <span><b>${flags} QA finding${flags === 1 ? "" : "s"}</b> — resolve in ` +
    `UISP/CRM (or waive on the checklist), then re-check.</span>` +
    `<button id="qa-recheck">Re-check</button>`;
  $("qa-recheck").addEventListener("click", (e) => recheckQa(e.target));
}

async function loadQa() {
  try {
    state.qa = await api(`/api/qa/${state.asOf}`);
  } catch { state.qa = null; renderQaAlert(0); return; }
  const qa = state.qa;
  const flags = Object.values(qa.counts).reduce((a, b) => a + b, 0);
  renderQaAlert(flags);
  const stat = $("stat-qa");
  stat.textContent = flags;
  stat.className = flags ? "flagged" : "clean";

  const section = (title, items, render, severity) => {
    if (!items.length) return "";
    return `<div class="qa-card ${severity}"><h3>${title} (${items.length})</h3>
            <ul>${items.slice(0, 12).map(render).join("")}</ul>
            ${items.length > 12 ? `<div class="meta">…and ${items.length - 12} more</div>` : ""}
            </div>`;
  };
  $("qa").innerHTML =
    `<div class="panel-head" style="display:flex;align-items:center">
       <span>Pre-filing checks · ${state.asOf}</span>
       <button id="qa-recheck-tab" style="margin-left:auto" class="chip">Re-check</button>
     </div>` +
    (qa.clean
    ? '<div class="qa-card ok"><h3>All checks clean ✓</h3><div class="meta">No subscribers outside footprint, no missing coordinates, all CRM plans matched, all tracts assigned.</div></div>'
    : "") +
    section("Subscribers outside filed footprint",
      qa.subscribers_outside_footprint,
      (o) => `<li>${crmLink(o.client_id)} · ${o.tier} · ${o.lat.toFixed(4)}, ${o.lon.toFixed(4)}</li>`,
      "bad") +
    section("Clients missing coordinates", qa.missing_coords,
      (m) => `<li>${crmLink(m.client_id)} — ${m.name || "?"} (fix in UISP CRM)</li>`, "") +
    section("Unmatched CRM plans", qa.unmatched_plans,
      (u) => `<li>"${u.name}" × ${u.count} (map in config/plans.yaml crm_match)</li>`, "") +
    section("Unassigned census tracts", qa.unassigned_tracts,
      (t) => `<li>${crmLink(t.client_id)}</li>`, "");
  $("qa-recheck-tab").addEventListener("click", (e) => recheckQa(e.target));
}

async function loadChecklist() {
  let items;
  try {
    items = await api(`/api/checklist/${state.asOf}`);
  } catch { return; }
  $("checklist").innerHTML =
    `<div class="panel-head">Cycle ${state.asOf}</div>` +
    items.map((item) =>
      `<div class="check-item${item.done ? " done" : ""}" data-id="${item.id}">
         <input type="checkbox" ${item.done ? "checked" : ""}>
         <div><div class="label">${item.label}</div>
         ${item.note ? `<div class="note">${item.note}</div>` : ""}</div>
       </div>`).join("");
  for (const el of document.querySelectorAll(".check-item")) {
    el.addEventListener("click", async (event) => {
      const box = el.querySelector("input");
      const done = event.target === box ? box.checked : !box.checked;
      box.checked = done;
      let note = null;
      if (done && el.dataset.id === "confirm") {
        note = prompt("Confirmation numbers / notes:") || null;
      }
      try {
        await api(`/api/checklist/${state.asOf}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: el.dataset.id, done, note }),
        });
        await loadChecklist();
      } catch (err) { toast(err.message, true); }
    });
  }
}

async function loadPlans() {
  if (!state.plans) state.plans = await api("/api/plans");
  const speeds = state.status ? state.status.tier_speeds : {};
  $("plans").innerHTML =
    `<div class="panel-head">Canonical registry (config/plans.yaml) — source of
     truth for filed speeds and site labels</div>` +
    state.plans.plans.map((p) =>
      `<div class="plan-card">
         <div class="row"><h3>${p.name}
           <span class="tier-badge ${p.tier}">${p.tier}</span></h3>
           <span class="price">$${Number(p.price_usd).toFixed(2)}/mo</span></div>
         <div class="meta">↓ ${p.down_mbps_advertised} Mbps · ↑ ${p.up_mbps_advertised} Mbps
           · ${p.latency_ms} ms · install $${p.install_usd}</div>
       </div>`).join("") +
    `<div class="panel-head">Filed BDC speeds (max advertised per tier)</div>` +
    Object.entries(speeds).map(([tier, s]) =>
      `<div class="plan-card"><div class="row"><h3>${tier}</h3>
       <span>${s.down_mbps} / ${s.up_mbps} Mbps</span></div></div>`).join("");
}

/* ---- map ------------------------------------------------------------- */

function initMap() {
  state.map = L.map("map", { zoomControl: true }).setView([39.5, -117.02], 12);
  L.tileLayer("https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png", {
    attribution: "© OpenStreetMap, © CARTO", maxZoom: 19,
  }).addTo(state.map);
}

async function loadMapLayers() {
  for (const tier of ["baseline", "wave"]) {
    if (state.layers[tier]) { state.map.removeLayer(state.layers[tier]); state.layers[tier] = null; }
    try {
      const fc = await api(`/api/coverage/${state.asOf}/${tier}`);
      state.layers[tier] = L.geoJSON(fc, { style: TIER_STYLE[tier] })
        .bindPopup(() => {
          const p = fc.features[0].properties;
          return `<b>${tier}</b> · ${p.max_advertised_download_speed}/${p.max_advertised_upload_speed} Mbps` +
                 `<br>${p.area_km2} km² · cfg <code>${p.config_hash}</code>`;
        });
      if (chipActive(tier)) state.layers[tier].addTo(state.map);
    } catch { /* not compiled */ }
  }
  if (state.layers.subs) { state.map.removeLayer(state.layers.subs); state.layers.subs = null; }
  try {
    const points = await api(`/api/subscribers/${state.asOf}`);
    const group = L.layerGroup(points.map((p) =>
      L.circleMarker([p.lat, p.lon], {
        radius: p.outside ? 6 : 3.5,
        color: p.outside ? "#f85149" : "#3fb950",
        weight: p.outside ? 2 : 1, fillOpacity: 0.7,
      }).bindPopup(`${crmLink(p.client_id)} · ${p.tier}` +
                   `${p.outside ? " · <b>OUTSIDE footprint</b>" : ""}`)));
    state.layers.subs = group;
    if (chipActive("subs")) group.addTo(state.map);
  } catch { /* not compiled */ }

  const fitted = state.layers.baseline || state.layers.wave;
  if (fitted) state.map.fitBounds(fitted.getBounds(), { padding: [30, 30] });
}

function chipActive(layer) {
  const chip = document.querySelector(`.chip[data-layer="${layer}"]`);
  return chip && chip.classList.contains("active");
}

/* ---- compile --------------------------------------------------------- */

async function startCompile() {
  try {
    await api("/api/compile", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ as_of: state.asOf }),
    });
  } catch (err) { toast(err.message, true); return; }
  $("compile-btn").disabled = true;
  $("compile-banner").hidden = false;
  state.polling = setInterval(pollCompile, 1500);
}

async function pollCompile() {
  let job;
  try { job = await api("/api/compile/status"); } catch { return; }
  const stepIndex = job.steps.indexOf(job.step) + 1;
  $("compile-step").textContent = job.step
    ? `${stepIndex}/${job.steps.length} ${job.step} — ${job.detail}` : "starting…";
  if (!job.running) {
    clearInterval(state.polling);
    $("compile-btn").disabled = false;
    $("compile-banner").hidden = true;
    if (job.error) toast(`Compile failed: ${job.error}`, true);
    else {
      const areas = Object.entries(job.result.tiers)
        .map(([t, a]) => `${t} ${a} km²`).join(", ");
      toast(`Bundle compiled: ${job.result.subscribers} subscribers · ${areas}`);
    }
    await loadStatus();
  }
}

/* ---- wiring ---------------------------------------------------------- */

for (const tab of document.querySelectorAll(".tab")) {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    tab.classList.add("active");
    $(tab.dataset.tab).classList.add("active");
    if (tab.dataset.tab === "plans") loadPlans().catch((e) => toast(e.message, true));
  });
}

for (const chip of document.querySelectorAll(".chip")) {
  chip.addEventListener("click", () => {
    chip.classList.toggle("active");
    const layer = state.layers[chip.dataset.layer];
    if (!layer) return;
    if (chip.classList.contains("active")) layer.addTo(state.map);
    else state.map.removeLayer(layer);
  });
}

$("compile-btn").addEventListener("click", startCompile);
$("refresh-btn").addEventListener("click", () =>
  loadStatus().catch((e) => toast(e.message, true)));

initMap();
loadStatus().then(async () => {
  // Resume the progress banner if a compile is already running.
  const job = await api("/api/compile/status").catch(() => null);
  if (job && job.running) {
    $("compile-btn").disabled = true;
    $("compile-banner").hidden = false;
    state.polling = setInterval(pollCompile, 1500);
  }
}).catch((e) => toast(e.message, true));
