// Vault panel: browse folders in the home folder and choose which one is the vault.
// Talks to /api/vault/ and /api/vault/browse/. The map redraws itself from the graph.sync event.

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

/**
 * @param {object} opts
 * @param {Function} opts.api        app.js api(url, options): JSON fetch with the token
 * @param {Function} opts.openPanel  open the drawer on a panel by name
 * @param {Function} opts.onLog      write a line to the HUD terminal (html)
 */
export function createVaultPanel({ api, openPanel, onLog }) {
  const current = $("vault-current");
  const crumbs = $("vault-crumbs");
  const list = $("vault-list");
  const useBtn = $("vault-use");
  const defaultBtn = $("vault-default");
  const msg = $("vault-msg");
  let here = "~";
  let opened = false; // the first refresh starts in the current vault
  let busy = false;

  function say(text, isError = false) {
    msg.textContent = text;
    msg.classList.toggle("is-error", isError);
  }

  function showState(s) {
    let html = `Current vault: <b>${esc(s.current)}</b>${s.chosen ? "" : " <span class=\"muted\">(default)</span>"}`;
    if (s.missing) html += `<div class="vault-warn">The folder you chose, ${esc(s.missing)}, is not there any more.</div>`;
    current.innerHTML = html;
    const name = $("workspace-name");
    if (name) name.textContent = s.current.split("/").pop() || "workspace";
  }

  function showFolder(data) {
    here = data.path;
    const parts = data.path === "~" ? [] : data.path.slice(2).split("/");
    let acc = "~";
    const links = [`<button type="button" data-path="~">~</button>`];
    for (const p of parts) {
      acc += `/${p}`;
      links.push(`<button type="button" data-path="${esc(acc)}">${esc(p)}</button>`);
    }
    crumbs.innerHTML = links.join("<span>/</span>");
    const rows = [];
    if (data.parent) rows.push(`<li data-path="${esc(data.parent)}"><span class="vault-name">..</span></li>`);
    for (const f of data.folders) {
      rows.push(`<li data-path="${esc(f.path)}"><span class="vault-name">${esc(f.name)}</span>${f.obsidian ? '<span class="vault-tag">Obsidian vault</span>' : ""}</li>`);
    }
    if (!data.folders.length) rows.push('<li class="empty">No folders here.</li>');
    list.innerHTML = rows.join("");
    useBtn.textContent = data.obsidian ? "Use this vault" : "Use this folder";
  }

  async function browse(path) {
    try {
      showFolder(await api(`/api/vault/browse/?path=${encodeURIComponent(path)}`));
      say("");
    } catch (err) {
      say(err.message, true);
    }
  }

  async function refresh() {
    try {
      const s = await api("/api/vault/");
      showState(s);
      if (!opened && s.current.startsWith("~")) here = s.current;
      opened = true;
    } catch (err) {
      say(err.message, true);
    }
    await browse(here);
  }

  async function choose(path) {
    if (busy) return;
    busy = true;
    useBtn.disabled = defaultBtn.disabled = true;
    say("Switching vault…");
    try {
      const s = await api("/api/vault/", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path }),
      });
      showState(s);
      say(`Vault ready: ${s.scan.synced} file(s) mapped, ${s.scan.removed} removed.`);
      onLog?.(`<b>vault</b> now ${esc(s.current)}`);
    } catch (err) {
      say(err.message, true);
    } finally {
      busy = false;
      useBtn.disabled = defaultBtn.disabled = false;
    }
  }

  list.addEventListener("click", (e) => {
    const li = e.target.closest("li[data-path]");
    if (li) browse(li.dataset.path);
  });
  crumbs.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-path]");
    if (b) browse(b.dataset.path);
  });
  useBtn.addEventListener("click", () => choose(here));
  defaultBtn.addEventListener("click", () => choose("default"));

  /** First run: no vault chosen and nothing in the default one, so ask for it. */
  async function openIfNotChosen() {
    try {
      const s = await api("/api/vault/");
      if (!s.chosen && s.default_empty) openPanel("vault");
    } catch (_) { /* the API light already shows the problem */ }
  }

  return { refresh, openIfNotChosen };
}
