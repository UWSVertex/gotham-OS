// Batcomputer HUD panels around the Gotham map: clock, gauges, agent dossier, signal
// waveform, breaking-news ticker, district bars, activity dot grid, console lights, faders.
// app.js owns the city state; this module only reads it and renders the panels.

const STATUSES = ["idle", "reading", "writing", "executing", "error"];
const STATUS_HEX = { idle: "#8fa9b8", reading: "#45d4ff", writing: "#ffb02e", executing: "#3dff94", error: "#ff4058" };
const WAVE_SECONDS = 120;
const TICKER_ITEMS = 10;
const RING = 125.66; // circumference of the gauge circle (r = 20)

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pad = (n) => String(n).padStart(2, "0");

function ago(ms) {
  if (!ms) return "never";
  const s = Math.max(0, (Date.now() - ms) / 1000);
  if (s < 60) return `${Math.floor(s)}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

function storageGet(key, fallback) {
  try { const v = localStorage.getItem(key); return v === null ? fallback : v; } catch (_) { return fallback; }
}
function storageSet(key, value) {
  try { localStorage.setItem(key, value); } catch (_) { /* storage blocked */ }
}

/**
 * @param {object} deps
 * @param {object} deps.state       app.js city state (districts, nodes, agents, lastActive…)
 * @param {object} deps.bloom       UnrealBloomPass, for the Glow fader
 * @param {object} deps.controls    OrbitControls, for the Orbit fader
 * @param {Function} deps.api       authenticated fetch helper from app.js
 * @param {Function} deps.recentNodes  returns recently touched nodes
 * @param {Function} deps.onDistrict   focus a district on the map
 * @param {Function} deps.onOpenFile   open a file in the inspector
 * @param {Function} deps.onAgent      fly to an agent
 */
export function createHud({ state, bloom, controls, api, recentNodes, onDistrict, onOpenFile, onAgent }) {
  const wave = new Array(WAVE_SECONDS).fill(0);
  let waveSecond = Math.floor(Date.now() / 1000);
  const ticker = [];
  let socketSince = null;
  let socketOk = false;
  let apiOk = null;
  let lastFileChange = 0;
  let activityTimer = null;
  let agentEventsToday = new Map(); // slug -> count, refreshed with the dossier

  // ---------- history: fill the terminal and ticker with recent events on first load ----------
  let historyLoaded = false;
  function stamp(iso) {
    const d = new Date(iso);
    const t = `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
    return d.toDateString() === new Date().toDateString() ? t : `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${t}`;
  }
  async function loadHistory() {
    if (historyLoaded || !state.agents.size) return;
    historyLoaded = true;
    const all = [];
    await Promise.all([...state.agents.values()].map(async (a) => {
      try {
        const data = await api(`/api/agents/${encodeURIComponent(a.slug)}/events/?limit=15`);
        for (const e of data.events) all.push({ ...e, who: a.name || a.slug });
      } catch (_) { /* skip this agent */ }
    }));
    all.sort((x, y) => Date.parse(y.created_at) - Date.parse(x.created_at)); // newest first
    const ol = $("log");
    // The terminal shows its first child at the bottom; history goes after any live lines.
    for (const e of all.slice(0, 30)) {
      const li = document.createElement("li");
      li.innerHTML = `<span class="t">${esc(stamp(e.created_at))}</span><b>${esc(e.who)}</b> ${esc(e.kind)}${e.path ? ` <span class="p">${esc(e.path)}</span>` : ""}${e.message ? ` — ${esc(e.message)}` : ""}`;
      ol.append(li);
    }
    const box = ol.closest(".terminal");
    if (box) box.scrollTop = box.scrollHeight;
    if (!ticker.length) {
      for (const e of all.slice(0, 6).reverse()) {
        pushTicker(`<b>${esc(e.who)}</b> ${esc(e.kind)}${e.path ? ` ${esc(e.path)}` : ""}${e.message ? ` — ${esc(e.message)}` : ""}`);
      }
    }
  }

  // ---------- clock ----------
  function tickClock() {
    const now = new Date();
    $("clock").innerHTML = `${pad(now.getHours())}:${pad(now.getMinutes())}<small>:${pad(now.getSeconds())}</small>`;
    $("clock-date").textContent = now.toLocaleDateString([], { weekday: "short", day: "2-digit", month: "short", year: "numeric" });
    renderServices();
  }

  // ---------- gauges ----------
  function setGauge(id, fraction, text, level = "") {
    const g = $(id);
    if (!g) return;
    g.classList.toggle("warn", level === "warn");
    g.classList.toggle("bad", level === "bad");
    g.querySelector(".val").style.strokeDashoffset = String(RING * (1 - Math.max(0, Math.min(1, fraction))));
    g.querySelector("b").textContent = text;
  }

  function renderGauges() {
    const agents = [...state.agents.values()];
    const active = agents.filter((a) => a.status && a.status !== "idle").length;
    const errors = agents.filter((a) => a.status === "error").length;
    setGauge("g-agents", agents.length ? active / agents.length : 0, `${active}/${agents.length}`, errors ? "bad" : "");
    const recent = recentNodes().length;
    setGauge("g-recent", state.nodes.size ? recent / state.nodes.size : 0, `${recent}`);
    setGauge("g-link", socketOk ? 1 : 0, socketOk ? "LIVE" : "OFF", socketOk ? "" : "bad");
  }

  // ---------- dossier (most recently active agent) ----------
  function renderDossier() {
    const agent = state.agents.get(state.lastActive) || [...state.agents.values()][0];
    const box = $("dossier");
    if (!agent) { box.innerHTML = '<p class="muted">No agents yet. Register one with the Python client or POST /api/agents/.</p>'; return; }
    const node = agent.node ? state.nodes.get(agent.node) : null;
    const district = node ? state.districts.find((d) => d.slug === node.district_slug) : null;
    const color = agent.color || "#45d4ff";
    const today = agentEventsToday.get(agent.slug);
    box.innerHTML = `
      <div class="portrait">
        <svg viewBox="0 0 74 88" aria-hidden="true">
          <path d="M37 14c-12 0-21 9-21 21M37 20c-9 0-15 7-15 15v10M37 26c-5 0-9 4-9 9v16M37 32c-2 0-3 1-3 3v20M37 14c12 0 21 9 21 21v8M37 20c9 0 15 7 15 15v16M37 26c5 0 9 4 9 9v20M40 35v24"/>
        </svg>
        <span class="orb" style="background:radial-gradient(circle at 35% 35%, #fff, ${esc(color)} 60%, #031018); box-shadow:0 0 18px ${esc(color)}"></span>
      </div>
      <div>
        <div class="name">${esc(agent.name || agent.slug)}</div>
        <div class="role" title="${esc(agent.description || "")}">${esc(agent.role || "field agent")}</div>
        <span class="badge status-${esc(agent.status)}">${esc(agent.status || "idle")}</span>
      </div>
      <dl>
        ${agent.provider ? `<dt>Runs on</dt><dd>${esc(agent.provider)}</dd>` : ""}
        ${agent.tools?.length ? `<dt>Tools</dt><dd>${esc(agent.tools.join(", "))}</dd>` : ""}
        <dt>Location</dt><dd title="${esc(agent.node || "")}">${esc(agent.node && agent.node === agent.config_path ? "home (its definition file)" : agent.node || "Wayne Tower plaza")}</dd>
        <dt>District</dt><dd>${esc(district ? district.name : "—")}</dd>
        <dt>Last seen</dt><dd>${esc(agent.last_seen_at ? ago(Date.parse(agent.last_seen_at)) : "never")}</dd>
        <dt>Today</dt><dd>${today === undefined ? "…" : `${today} event${today === 1 ? "" : "s"}`}</dd>
      </dl>`;
    box.onclick = () => onAgent(agent.slug);
  }

  async function refreshAgentToday(slug) {
    if (!slug) return;
    try {
      const data = await api(`/api/agents/${encodeURIComponent(slug)}/events/?limit=500`);
      const midnight = new Date(); midnight.setHours(0, 0, 0, 0);
      agentEventsToday.set(slug, data.events.filter((e) => Date.parse(e.created_at) >= midnight.getTime()).length);
      renderDossier();
    } catch (_) { /* the dossier just shows "…" */ }
  }

  // ---------- signal waveform ----------
  const canvas = $("wave");
  const ctx = canvas.getContext("2d");

  function shiftWave() {
    const now = Math.floor(Date.now() / 1000);
    while (waveSecond < now) { wave.shift(); wave.push(0); waveSecond++; }
  }

  function drawWave(time) {
    shiftWave();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    if (!w || !h) return;
    if (canvas.width !== Math.round(w * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const mid = h / 2;
    const max = Math.max(4, ...wave);
    const bw = w / WAVE_SECONDS;

    // Highlight window: the last 10 seconds.
    ctx.fillStyle = "rgba(255, 176, 46, 0.12)";
    ctx.fillRect(w - bw * 10, 0, bw * 10, h);

    // Idle carrier: a faint moving line so a quiet city still looks powered on.
    ctx.strokeStyle = "rgba(69, 212, 255, 0.35)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let x = 0; x <= w; x += 2) {
      const y = mid + Math.sin(x * 0.08 + time * 3) * 1.5 + Math.sin(x * 0.021 - time * 1.3) * 1.2;
      x ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
    }
    ctx.stroke();

    // Real events: mirrored bars, one per second.
    wave.forEach((n, i) => {
      if (!n) return;
      const amp = (n / max) * (h / 2 - 3);
      const x = i * bw;
      ctx.fillStyle = i >= WAVE_SECONDS - 10 ? "#ffb02e" : "#45d4ff";
      ctx.shadowColor = ctx.fillStyle;
      ctx.shadowBlur = 6;
      ctx.fillRect(x, mid - amp, Math.max(1.5, bw - 1), amp * 2);
    });
    ctx.shadowBlur = 0;
    const perMinute = wave.slice(-60).reduce((a, b) => a + b, 0);
    $("wave-rate").textContent = `${perMinute} ev/min`;
  }

  // ---------- ticker ----------
  function pushTicker(html) {
    ticker.unshift(html);
    ticker.length = Math.min(ticker.length, TICKER_ITEMS);
    const track = $("ticker");
    track.innerHTML = ticker.join("<i>◆</i>");
    // Keep a steady reading speed whatever the text length.
    track.style.setProperty("--ticker-time", `${Math.max(18, track.textContent.length * 0.22)}s`);
    track.style.animation = "none";
    void track.offsetWidth; // restart the scroll from the right
    track.style.animation = "";
  }

  // ---------- districts ----------
  function renderDistricts() {
    const box = $("district-bars");
    const counts = new Map(state.districts.map((d) => [d.slug, { files: 0, recent: 0, agents: 0 }]));
    const recentSet = new Set(recentNodes().map((n) => n.path));
    for (const n of state.nodes.values()) {
      const c = counts.get(n.district_slug);
      if (!c) continue;
      c.files++;
      if (recentSet.has(n.path)) c.recent++;
    }
    for (const a of state.agents.values()) {
      const n = a.node && state.nodes.get(a.node);
      const c = n && counts.get(n.district_slug);
      if (c) c.agents++;
    }
    const max = Math.max(1, ...[...counts.values()].map((c) => c.files));
    box.innerHTML = state.districts.map((d) => {
      const c = counts.get(d.slug);
      return `
        <div class="dbar" data-slug="${esc(d.slug)}" style="color:${esc(d.color)}" title="Show ${esc(d.name)} on the map">
          <b><i style="background:${esc(d.color)}"></i><span style="color:var(--text)">${esc(d.name.replace(/\s*\(.*\)$/, ""))}</span></b>
          <span class="num">${c.files}</span>
          <div class="track"><div class="fill" style="width:${(c.files / max) * 100}%"></div></div>
          <small>${c.recent} recent · ${c.agents} agent${c.agents === 1 ? "" : "s"} on site</small>
        </div>`;
    }).join("") || '<p class="muted">No districts yet.</p>';
  }
  $("district-bars").addEventListener("click", (e) => {
    const row = e.target.closest(".dbar");
    if (row) onDistrict(row.dataset.slug);
  });

  // ---------- activity dot grid ----------
  async function refreshActivity() {
    const box = $("activity-grid");
    try {
      const data = await api("/api/activity/?days=14&limit=12");
      apiOk = true;
      const days = data.days.length;
      const colorOf = (slug) => state.districts.find((d) => d.slug === slug)?.color || "#45d4ff";
      const header = data.days.map((d, i) => `<span class="hd">${i % 7 === 6 || i === days - 1 ? esc(d.slice(8)) : ""}</span>`).join("");
      const maxTotal = Math.max(1, ...data.totals);
      const rows = data.files.map((f) => {
        const dots = f.counts.map((n) => `<span class="dot${n ? " on" : ""}" style="${n ? `color:${esc(colorOf(f.district))};transform:scale(${Math.min(1.5, 0.8 + n * 0.12)})` : ""}" title="${n} event${n === 1 ? "" : "s"}"></span>`).join("");
        return `<span class="rl" data-path="${esc(f.path)}" title="${esc(f.path)}">${esc(f.title)}</span>${dots}`;
      }).join("");
      const totals = data.totals.map((n) => `<span class="dot${n ? " on" : ""}" style="${n ? `color:#ffb02e;transform:scale(${0.7 + (n / maxTotal) * 0.8})` : ""}" title="${n} events"></span>`).join("");
      box.innerHTML = data.files.length
        ? `<div class="agrid" style="--days:${days}"><span class="hd"></span>${header}${rows}<span class="rl total">All agents</span>${totals}</div>`
        : '<p class="muted">No agent activity in the last 14 days. Agents appear here when they read or write files.</p>';
    } catch (err) {
      apiOk = false;
      box.innerHTML = `<p class="muted">Could not load activity: ${esc(err.message)}</p>`;
    }
    renderServices();
  }
  $("activity-grid").addEventListener("click", (e) => {
    const row = e.target.closest(".rl[data-path]");
    if (row) onOpenFile(row.dataset.path);
  });
  function scheduleActivity(delay = 2500) {
    clearTimeout(activityTimer);
    activityTimer = setTimeout(refreshActivity, delay);
  }

  // ---------- console: agent-state lights and services ----------
  function renderLeds() {
    const counts = Object.fromEntries(STATUSES.map((s) => [s, 0]));
    for (const a of state.agents.values()) counts[a.status in counts ? a.status : "idle"]++;
    $("leds").innerHTML = STATUSES.map((s) => {
      const lit = Math.min(counts[s], 6);
      const leds = Array.from({ length: 6 }, (_, i) => `<i class="led${i < lit ? " on" : ""}"></i>`).join("");
      return `<div class="led-col" style="color:${STATUS_HEX[s]}" title="${counts[s]} ${s}"><span class="led-row">${leds}</span><b>${counts[s]}</b><span>${s}</span></div>`;
    }).join("");
  }

  function setSvc(id, level, text) {
    const el = $(id);
    el.classList.remove("ok", "warn", "bad");
    if (level) el.classList.add(level);
    el.querySelector("span").textContent = text;
  }

  function renderServices() {
    setSvc("svc-socket", socketOk ? "ok" : "bad", socketOk ? `up ${ago(socketSince).replace(" ago", "")}` : "reconnecting");
    setSvc("svc-api", apiOk === null ? "" : apiOk ? "ok" : "bad", apiOk === null ? "—" : apiOk ? "ok" : "error");
    const lastSnapshotChange = Math.max(0, ...[...state.nodes.values()].map((n) => (n.last_modified_at ? Date.parse(n.last_modified_at) : 0)));
    const last = Math.max(lastFileChange, lastSnapshotChange);
    setSvc("svc-files", last ? (Date.now() - last < 86400000 ? "ok" : "warn") : "", last ? `changed ${ago(last)}` : "no changes");
  }

  // ---------- faders ----------
  function bindFader(inputId, outputId, key, apply) {
    const input = $(inputId);
    const output = $(outputId);
    const saved = parseFloat(storageGet(key, input.value));
    input.value = String(Number.isFinite(saved) ? saved : input.value);
    const update = () => {
      const v = parseFloat(input.value);
      output.textContent = v.toFixed(2);
      apply(v);
      storageSet(key, String(v));
    };
    input.addEventListener("input", update);
    update();
  }
  bindFader("glow", "glow-out", "gotham-glow", (v) => { bloom.strength = v; });
  bindFader("orbit-speed", "orbit-out", "gotham-orbit", (v) => { controls.autoRotateSpeed = v; });

  // ---------- loops ----------
  tickClock();
  setInterval(tickClock, 1000);
  setInterval(refreshActivity, 60000);
  refreshActivity();

  return {
    /** Re-render everything that depends on the snapshot. */
    render() {
      loadHistory();
      renderGauges();
      renderDossier();
      renderDistricts();
      renderLeds();
      renderServices();
    },
    /** Called for every WebSocket message. */
    onEvent(event, p) {
      if (event !== "pong" && event !== "graph.sync") {
        shiftWave();
        wave[WAVE_SECONDS - 1]++;
      }
      if (event === "agent.event") {
        const who = state.agents.get(p.agent)?.name || p.agent;
        pushTicker(`<b>${esc(who)}</b> ${esc(p.kind)}${p.path ? ` ${esc(p.path)}` : ""}${p.message ? ` — ${esc(p.message)}` : ""}`);
        scheduleActivity();
        if (p.agent) refreshAgentToday(p.agent);
      } else if (event === "file.updated" || event === "file.deleted") {
        lastFileChange = Date.now();
        pushTicker(`<b>File</b> ${event === "file.updated" ? "updated" : "deleted"} ${esc(p.path)}`);
      } else if (event === "agent.registered") {
        pushTicker(`<b>${esc(p.name)}</b> arrived in Gotham`);
      }
      if (event.startsWith("agent.")) { renderGauges(); renderDossier(); renderLeds(); renderDistricts(); }
    },
    setSocket(ok) {
      if (ok && !socketOk) socketSince = Date.now();
      socketOk = ok;
      renderGauges();
      renderServices();
    },
    setApi(ok) { apiOk = ok; renderServices(); },
    lastActiveChanged(slug) { if (slug && !agentEventsToday.has(slug)) refreshAgentToday(slug); },
    focusMonitor(name) {
      const el = $(name === "agents" ? "mon-agents" : name === "telemetry" ? "mon-telemetry" : `mon-${name}`);
      if (!el) return;
      el.scrollIntoView({ behavior: "smooth", block: "nearest" });
      el.animate([{ filter: "brightness(1.8)" }, { filter: "brightness(1)" }], { duration: 700 });
    },
    frame(time) { drawWave(time); },
  };
}
