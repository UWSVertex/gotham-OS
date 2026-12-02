// Comms: pick a local model (Ollama) and chat with it as Alfred. Replies stream in.
// Also shows whether VoiceStudio is reachable (speaking comes in a later step).

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function storageGet(key, fallback) {
  try { const v = localStorage.getItem(key); return v === null ? fallback : v; } catch (_) { return fallback; }
}
function storageSet(key, value) {
  try { localStorage.setItem(key, value); } catch (_) { /* storage blocked */ }
}

function formatSize(bytes) {
  if (!bytes) return "";
  return `${(bytes / 1e9).toFixed(1)} GB`;
}

/**
 * @param {object} opts
 * @param {string} opts.token     API token (empty when none is configured)
 * @param {Function} opts.onLog   write a line to the HUD terminal (html)
 * @param {Function} opts.onSignal  tick the HUD signal waveform
 */
export function initComms({ token, onLog, onSignal }) {
  const select = $("model-select");
  const log = $("comms-log");
  const input = $("comms-input");
  const sendBtn = $("comms-send");
  const stopBtn = $("comms-stop");
  const meta = $("comms-meta");
  const persona = $("persona");
  const conversation = []; // [{role, content}]
  let controller = null;

  const headers = (extra = {}) => ({ ...(token ? { Authorization: `Bearer ${token}` } : {}), ...extra });

  function setSvc(id, level, text) {
    const el = $(id);
    if (!el) return;
    el.classList.remove("ok", "warn", "bad");
    if (level) el.classList.add(level);
    el.querySelector("span").textContent = text;
  }

  // ---------- models ----------
  async function loadModels() {
    select.innerHTML = '<option value="">Loading models…</option>';
    try {
      const res = await fetch("/api/llm/models/", { headers: headers() });
      const data = await res.json();
      if (!data.available) throw new Error(data.error || "Ollama is not available");
      if (!data.models.length) {
        select.innerHTML = '<option value="">No models installed (ollama pull …)</option>';
        setSvc("svc-brain", "warn", "no models");
        return;
      }
      const saved = storageGet("gotham-model", "");
      select.innerHTML = data.models.map((m) => {
        const bits = [m.parameters, m.quantization, formatSize(m.size)].filter(Boolean).join(" · ");
        return `<option value="${esc(m.name)}">${esc(m.name)}${bits ? ` — ${esc(bits)}` : ""}</option>`;
      }).join("");
      if (data.models.some((m) => m.name === saved)) select.value = saved;
      setSvc("svc-brain", "ok", select.value);
    } catch (err) {
      select.innerHTML = '<option value="">Ollama offline</option>';
      setSvc("svc-brain", "bad", "offline");
      addMessage("error", `Could not load models: ${err.message}. Is Ollama running?`);
    }
  }
  select.addEventListener("change", () => {
    storageSet("gotham-model", select.value);
    setSvc("svc-brain", select.value ? "ok" : "warn", select.value || "none");
  });
  $("comms-refresh").addEventListener("click", () => { loadModels(); loadVoice(); loadCrew(); });

  async function loadVoice() {
    try {
      const res = await fetch("/api/voice/status/", { headers: headers() });
      const data = await res.json();
      if (data.available) setSvc("svc-voice", "ok", `${data.voices.length} voice${data.voices.length === 1 ? "" : "s"}`);
      else setSvc("svc-voice", "bad", "VoiceStudio off");
    } catch (_) {
      setSvc("svc-voice", "bad", "VoiceStudio off");
    }
  }

  persona.checked = storageGet("gotham-persona", "1") === "1";
  persona.addEventListener("change", () => storageSet("gotham-persona", persona.checked ? "1" : "0"));

  // ---------- messages ----------
  function addMessage(kind, text) {
    log.querySelector(".comms-empty")?.remove();
    const div = document.createElement("div");
    div.className = `msg ${kind}`;
    const who = kind === "user" ? "You" : kind === "alfred" ? "Alfred" : "System";
    div.innerHTML = `<span class="who">${who}</span><span class="text"></span>`;
    div.querySelector(".text").textContent = text;
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
    return div;
  }

  function setBusy(busy) {
    sendBtn.disabled = busy;
    $("comms-mission").disabled = busy;
    stopBtn.hidden = !busy;
    select.disabled = busy;
  }

  async function send(text) {
    const model = select.value;
    if (!model) { addMessage("error", "Choose a model first."); return; }
    conversation.push({ role: "user", content: text });
    addMessage("user", text);
    const bubble = addMessage("alfred", "");
    bubble.classList.add("streaming");
    const textEl = bubble.querySelector(".text");
    let reply = "";
    let assignRequest = null; // set when Alfred decides to hand the work to the crew
    const started = performance.now();
    let firstTokenAt = null;
    controller = new AbortController();
    setBusy(true);
    meta.textContent = "thinking…";
    onSignal?.();
    try {
      const res = await fetch("/api/llm/chat/", {
        method: "POST",
        headers: headers({ "Content-Type": "application/json" }),
        body: JSON.stringify({ model, messages: conversation, persona: persona.checked }),
        signal: controller.signal,
      });
      if (!res.ok) {
        let msg = `HTTP ${res.status}`;
        try { msg = (await res.json()).error || msg; } catch (_) { /* not JSON */ }
        throw new Error(msg);
      }
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let done = null;
      while (true) {
        const { value, done: finished } = await reader.read();
        if (finished) break;
        buffer += decoder.decode(value, { stream: true });
        let nl;
        while ((nl = buffer.indexOf("\n")) >= 0) {
          const line = buffer.slice(0, nl).trim();
          buffer = buffer.slice(nl + 1);
          if (!line) continue;
          const msg = JSON.parse(line);
          if (msg.error) throw new Error(msg.error);
          if (msg.assign) assignRequest = msg.assign;
          if (msg.delta) {
            if (firstTokenAt === null) { firstTokenAt = performance.now(); meta.textContent = "replying…"; }
            reply += msg.delta;
            textEl.textContent = reply;
            log.scrollTop = log.scrollHeight;
          }
          if (msg.done) done = msg;
        }
      }
      if (assignRequest && !reply.trim()) {
        reply = "Very good, sir. I shall put that to the crew.";
        textEl.textContent = reply;
      }
      conversation.push({ role: "assistant", content: reply });
      const secs = ((performance.now() - started) / 1000).toFixed(1);
      const tps = done?.eval_count && done?.eval_duration ? (done.eval_count / (done.eval_duration / 1e9)).toFixed(0) : null;
      const stats = `${done?.model || model} · ${secs}s${tps ? ` · ${tps} tok/s` : ""}${firstTokenAt ? ` · first word ${((firstTokenAt - started) / 1000).toFixed(1)}s` : ""}`;
      bubble.insertAdjacentHTML("beforeend", `<span class="stats">${esc(stats)}</span>`);
      meta.textContent = "";
      onLog?.(`<b>Alfred</b> replied via <span class="p">${esc(model)}</span> (${esc(secs)}s)`);
      onSignal?.();
    } catch (err) {
      if (err.name === "AbortError") {
        if (reply) conversation.push({ role: "assistant", content: reply });
        else conversation.pop(); // nothing came back: drop the unanswered question
        bubble.insertAdjacentHTML("beforeend", '<span class="stats">stopped</span>');
      } else {
        conversation.pop();
        bubble.remove();
        addMessage("error", err.message);
      }
      meta.textContent = "";
    } finally {
      bubble.classList.remove("streaming");
      controller = null;
      setBusy(false);
      input.focus();
    }
    // Alfred chose to delegate: plan it as a mission (you still approve before anyone starts).
    if (assignRequest) sendMission(assignRequest, { echo: false });
  }

  // ---------- missions: Alfred plans, the crew works, Alfred reports ----------
  const missionCards = new Map(); // mission id -> card element
  const reported = new Set();     // missions whose report is already in the conversation
  const STATE_LABEL = {
    planning: "planning", awaiting_approval: "needs your OK", running: "crew at work",
    reporting: "Alfred is writing", done: "done", failed: "failed", cancelled: "cancelled",
  };

  // The prompt for a step that was refused a folder outside the vault: allow it for this step, or deny.
  function accessPrompt(st) {
    const who = esc(st.agent_name.split(" · ")[0]);
    const folders = (st.requested_folders || []).map((f) =>
      `<div class="folder"><code>${esc(f)}</code><button class="btn primary" data-allow="${st.id}" data-folder="${esc(f)}">Allow this folder</button></div>`).join("");
    return `<div class="access"><span class="note">${who} needs access to a folder outside the vault. Allowing it lets ${who} read it for this step only.</span>${folders}<button class="btn ghost" data-deny="${st.id}">Deny</button></div>`;
  }

  function renderMission(m) {
    log.querySelector(".comms-empty")?.remove();
    let card = missionCards.get(m.id);
    if (!card) {
      card = document.createElement("div");
      card.className = "mission";
      missionCards.set(m.id, card);
      log.appendChild(card);
    }
    const steps = (m.steps || []).map((st) => `
      <li>
        <span class="chip ${esc(st.status)}">${esc(st.status === "pending" ? "planned" : st.status)}</span>
        <b>${esc(st.agent_name)}</b>
        <span class="note">${st.runner ? esc(st.runner) : ""}</span>
        <span class="instr">${esc(st.instruction)}</span>
        ${st.status === "blocked" ? accessPrompt(st) : ""}
        ${st.output || st.error ? `<details><summary>${st.error ? "error" : "report from " + esc(st.agent_name.split(" · ")[0])}</summary><pre>${esc(st.output || st.error)}</pre></details>` : ""}
      </li>`).join("");
    const awaiting = m.status === "awaiting_approval";
    card.innerHTML = `
      <div class="mission-head">Mission ${m.id}<span class="state chip ${esc(m.status)}">${esc(STATE_LABEL[m.status] || m.status)}</span></div>
      ${m.reply && m.status !== "done" || (m.reply && m.steps?.length) ? `<div class="plan">${esc(m.reply)}</div>` : ""}
      ${steps ? `<ol>${steps}</ol>` : ""}
      ${awaiting ? `<div class="actions"><button class="btn primary" data-approve="${m.id}">Approve</button><button class="btn ghost" data-cancel="${m.id}">Cancel</button><span class="note">Each step runs the agent once (uses Copilot credits). Start the runner with <code>gotham-runner</code>.</span></div>` : ""}
      ${m.status === "running" && (m.steps || []).some((st) => st.status === "queued") && !(m.steps || []).some((st) => st.status === "running") ? `<div class="note">Waiting for a runner… start it in a terminal with <code>gotham-runner</code>.</div>` : ""}
      ${m.summary ? `<div class="report"><span class="who">Alfred's report</span>${esc(m.summary)}</div>` : ""}
      ${m.error ? `<div class="err">${esc(m.error)}</div>` : ""}`;
    if (m.summary && !reported.has(m.id)) {
      reported.add(m.id);
      conversation.push({ role: "assistant", content: m.summary }); // so you can ask follow-ups
    }
    log.scrollTop = log.scrollHeight;
  }

  async function missionAction(id, action) {
    try {
      const res = await fetch(`/api/missions/${id}/${action}/`, { method: "POST", headers: headers() });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
      renderMission(data.mission);
      onLog?.(`<b>Mission ${id}</b> ${action === "approve" ? "approved — crew dispatched" : "cancelled"}`);
    } catch (err) {
      addMessage("error", `Could not ${action} mission ${id}: ${err.message}`);
    }
  }
  // Your answer to "may the agent read this folder?": allow it for this step only, or deny.
  async function stepAccess(stepId, allow, folder) {
    try {
      const body = allow ? { allow: true, folders: [folder] } : { allow: false };
      const res = await fetch(`/api/missions/steps/${stepId}/access/`, {
        method: "POST",
        headers: headers({ "Content-Type": "application/json" }),
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
      if (data.mission.kind !== "direct" || missionCards.has(data.mission.id)) renderMission(data.mission);
      onLog?.(`<b>Access</b> ${allow ? `allowed ${esc(folder)} for one step` : "denied"}`);
    } catch (err) {
      addMessage("error", `Could not answer the access request: ${err.message}`);
    }
  }
  log.addEventListener("click", (e) => {
    const approve = e.target.closest("[data-approve]");
    const cancelBtn = e.target.closest("[data-cancel]");
    const allowBtn = e.target.closest("[data-allow]");
    const denyBtn = e.target.closest("[data-deny]");
    if (approve) { approve.disabled = true; missionAction(approve.dataset.approve, "approve"); }
    if (cancelBtn) missionAction(cancelBtn.dataset.cancel, "cancel");
    if (allowBtn) { allowBtn.disabled = true; stepAccess(allowBtn.dataset.allow, true, allowBtn.dataset.folder); }
    if (denyBtn) { denyBtn.disabled = true; stepAccess(denyBtn.dataset.deny, false); }
  });

  async function sendMission(text, { echo = true } = {}) {
    const model = select.value;
    if (!model) { addMessage("error", "Choose a model for Alfred first."); return; }
    if (echo) {
      addMessage("user", text);
      conversation.push({ role: "user", content: text });
    }
    const waiting = addMessage("alfred", "Very good, sir. Let me consider who should handle this…");
    waiting.classList.add("streaming");
    setBusy(true);
    try {
      const res = await fetch("/api/missions/", {
        method: "POST",
        headers: headers({ "Content-Type": "application/json" }),
        body: JSON.stringify({ request: text, model }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
      waiting.remove();
      renderMission(data.mission);
      onLog?.(`<b>Alfred</b> planned mission ${data.mission.id} (${data.mission.steps.length} step${data.mission.steps.length === 1 ? "" : "s"})`);
    } catch (err) {
      waiting.remove();
      if (echo) conversation.pop();
      addMessage("error", `Alfred could not plan that: ${err.message}`);
    } finally {
      setBusy(false);
      input.focus();
    }
  }

  $("comms-mission").addEventListener("click", () => {
    const text = input.value.trim();
    if (!text || controller) return;
    input.value = "";
    sendMission(text);
  });

  // ---------- direct comms with one crew agent ----------
  const toSelect = $("comms-to");
  const crew = new Map();          // slug -> agent
  const histories = new Map();     // slug -> [{role, content}]
  const pendingDirect = new Map(); // mission id -> {bubble, slug}

  async function loadCrew() {
    try {
      const res = await fetch("/api/agents/", { headers: headers() });
      const data = await res.json();
      const current = toSelect.value;
      crew.clear();
      for (const a of data.agents || []) {
        if (a.config_path && (a.provider || "").toLowerCase() === "copilot") crew.set(a.slug, a);
      }
      toSelect.innerHTML = '<option value="alfred">Alfred · Local (orchestrator)</option>' +
        [...crew.values()].map((a) => `<option value="${esc(a.slug)}">${esc(a.name)}</option>`).join("");
      if (current && (current === "alfred" || crew.has(current))) toSelect.value = current;
      applyTarget();
    } catch (_) { /* roster not ready yet */ }
  }

  function target() { return toSelect.value || "alfred"; }

  function applyTarget() {
    const agent = crew.get(target());
    $("alfred-bar").hidden = Boolean(agent);
    $("comms-mission").hidden = Boolean(agent);
    input.placeholder = agent
      ? `Message ${agent.name.split(" · ")[0]}…  (Enter to send · each message runs the agent once and uses Copilot credits)`
      : "Speak to Alfred…  Enter: chat · Ctrl+Enter: assign to the crew";
  }
  toSelect.addEventListener("change", () => { applyTarget(); input.focus(); });

  function addAgentMessage(agent, text) {
    log.querySelector(".comms-empty")?.remove();
    const div = document.createElement("div");
    div.className = "msg agent";
    div.style.setProperty("--agent-color", agent.color || "#45d4ff");
    div.innerHTML = `<span class="who">${esc(agent.name.split(" · ")[0])}</span><span class="text"></span>`;
    div.querySelector(".text").textContent = text;
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
    return div;
  }

  async function sendDirect(slug, text) {
    const agent = crew.get(slug);
    const history = histories.get(slug) || [];
    addMessage("user", text).querySelector(".who").textContent = `You → ${agent.name.split(" · ")[0]}`;
    const bubble = addAgentMessage(agent, "");
    bubble.classList.add("streaming");
    bubble.insertAdjacentHTML("beforeend", '<span class="wait">Sent. Waiting for the crew to pick it up… (if this does not start, restart Gotham so its built-in runner comes on)</span>');
    try {
      const res = await fetch("/api/missions/", {
        method: "POST",
        headers: headers({ "Content-Type": "application/json" }),
        body: JSON.stringify({ agent: slug, request: text, history: history.slice(-8) }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
      history.push({ role: "user", content: text });
      histories.set(slug, history);
      pendingDirect.set(data.mission.id, { bubble, slug });
      onLog?.(`<b>You</b> → ${esc(agent.name)}: ${esc(text.slice(0, 80))}`);
    } catch (err) {
      bubble.remove();
      addMessage("error", `Could not reach ${agent.name}: ${err.message}`);
    }
  }

  function updateDirect(m) {
    const pending = pendingDirect.get(m.id);
    if (!pending) return;
    const { bubble, slug } = pending;
    const wait = bubble.querySelector(".wait");
    const step = (m.steps || [])[0];
    if (step?.status === "running" && wait) wait.textContent = `Working on it (runner: ${step.runner})…`;
    bubble.querySelector(".access")?.remove();
    if (step?.status === "blocked") {
      if (wait) wait.textContent = "Waiting for your OK on folder access…";
      bubble.insertAdjacentHTML("beforeend", accessPrompt(step));
    }
    if (m.status === "done" || m.status === "failed") {
      pendingDirect.delete(m.id);
      bubble.classList.remove("streaming");
      wait?.remove();
      if (m.status === "done") {
        bubble.querySelector(".text").textContent = m.summary || "(no answer)";
        const history = histories.get(slug) || [];
        history.push({ role: "assistant", content: m.summary || "" });
        histories.set(slug, history);
      } else {
        bubble.remove();
        addMessage("error", m.error || "The agent could not answer.");
      }
      log.scrollTop = log.scrollHeight;
    }
  }

  $("comms-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text || controller) return;
    input.value = "";
    if (crew.has(target())) sendDirect(target(), text);
    else send(text);
  });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !e.isComposing) {
      e.preventDefault();
      $("comms-mission").click();
    } else if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      $("comms-form").requestSubmit();
    }
  });
  stopBtn.addEventListener("click", () => controller?.abort());
  $("comms-clear").addEventListener("click", () => {
    controller?.abort();
    conversation.length = 0;
    log.innerHTML = '<div class="comms-empty">Conversation cleared.</div>';
  });

  loadModels();
  loadVoice();
  loadCrew();
  setInterval(loadVoice, 30000);

  // Show recent unfinished missions after a reload.
  (async () => {
    try {
      const res = await fetch("/api/missions/?limit=5", { headers: headers() });
      const data = await res.json();
      for (const m of (data.missions || []).reverse()) {
        const waitingForYou = (m.steps || []).some((st) => st.status === "blocked");
        if ((m.kind !== "direct" && ["awaiting_approval", "running", "reporting"].includes(m.status)) || waitingForYou) renderMission(m);
      }
    } catch (_) { /* no missions yet */ }
  })();

  return {
    focus() { setTimeout(() => input.focus(), 50); },
    talkTo(slug) {
      toSelect.value = slug === "alfred" || crew.has(slug) ? slug : "alfred";
      applyTarget();
      setTimeout(() => input.focus(), 50);
    },
    onEvent(event, payload) {
      if (event === "agent.registered") { loadCrew(); return; }
      if (event !== "mission.updated" || !payload?.id) return;
      if (payload.kind === "direct") {
        updateDirect(payload);
        if (missionCards.has(payload.id)) renderMission(payload); // a direct card shown after a reload
        return;
      }
      const known = missionCards.has(payload.id);
      if (known || ["awaiting_approval", "running", "reporting"].includes(payload.status)) renderMission(payload);
      if (payload.status === "done" && known) onLog?.(`<b>Alfred</b> reported on mission ${payload.id}`);
    },
  };
}
