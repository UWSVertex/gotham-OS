// Gotham Agent OS — the animated Gotham memory map, live agents, and the app shell.
// Data flow: GET /api/graph/ gives the full state; the /ws/city/ socket streams changes.
import * as THREE from "three";
import { OrbitControls } from "city/controls";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
import { buildGotham, LAND_Y } from "city/map"; // versioned in the page's import map
import { createHud } from "city/hud";
import { initComms } from "city/comms";
import { createVaultPanel } from "city/vault";

const WS_PATH = JSON.parse(document.getElementById("city-ws-path").textContent);

// The desktop launcher opens the page as /#token=... The fragment never reaches the
// server. Read it once, keep it for this tab, then remove it from the address bar.
const API_TOKEN = (() => {
  const match = window.location.hash.match(/(?:^#|&)token=([^&]+)/);
  let token = null;
  if (match) {
    token = decodeURIComponent(match[1]);
    try { sessionStorage.setItem("agentos-token", token); } catch (_) { /* storage blocked */ }
    history.replaceState(null, "", window.location.pathname + window.location.search);
  } else {
    try { token = sessionStorage.getItem("agentos-token"); } catch (_) { /* storage blocked */ }
  }
  return token || "";
})();

const STATUS_COLOR = { idle: 0x9aa3b2, reading: 0x7dd3fc, writing: 0xffbf69, executing: 0x7fe0a8, error: 0xff6b7d };
const RECENT_WINDOW_MS = 7 * 24 * 3600 * 1000;
const FILE_LABELS = 6;
const VIEWS = {
  "3d": { polar: 0.98, distance: 1150 },
  map: { polar: 0.14, distance: 1500 },
};
const HOME_TARGET = new THREE.Vector3(40, 0, 110);

// ---------- helpers ----------------------------------------------------------

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const hhmmss = () => new Date().toLocaleTimeString([], { hour12: false });

function timeAgo(iso) {
  if (!iso) return "never";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

function touchedAt(node) {
  const a = node.last_accessed_at ? Date.parse(node.last_accessed_at) : 0;
  const m = node.last_modified_at ? Date.parse(node.last_modified_at) : 0;
  return Math.max(a, m);
}

function recency(node) {
  const t = touchedAt(node);
  if (!t) return 0;
  const hours = (Date.now() - t) / 3600000;
  return Math.exp(-hours / 36);
}

async function api(url, options = {}) {
  const headers = { Accept: "application/json", ...(options.headers || {}) };
  if (API_TOKEN) headers.Authorization = `Bearer ${API_TOKEN}`;
  const res = await fetch(url, { ...options, headers });
  let body = {};
  try { body = await res.json(); } catch (_) { /* not JSON */ }
  if (!res.ok) throw new Error(body.error || `HTTP ${res.status}`);
  return body;
}

function radialTexture(inner, outer) {
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const g = c.getContext("2d");
  const grad = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  grad.addColorStop(0, inner);
  grad.addColorStop(1, outer);
  g.fillStyle = grad;
  g.fillRect(0, 0, 128, 128);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

// ---------- renderer, scene, camera -----------------------------------------

const viewport = $("viewport");
const canvas = $("city");
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.75));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;

const scene = new THREE.Scene();
scene.background = new THREE.Color("#05080b");
scene.fog = new THREE.FogExp2("#05080b", 0.00036);

const camera = new THREE.PerspectiveCamera(42, 1, 1, 9000);
const controls = new OrbitControls(camera, canvas);
controls.enableDamping = true;
controls.dampingFactor = 0.07;
controls.maxPolarAngle = 1.32;
controls.minDistance = 90;
controls.maxDistance = 2800;
controls.autoRotate = true;
controls.autoRotateSpeed = 0.22;
controls.target.copy(HOME_TARGET);

scene.add(new THREE.HemisphereLight(0x6a7fa8, 0x05080b, 0.75));
const moon = new THREE.DirectionalLight(0xb8c8ff, 0.9);
moon.position.set(-500, 900, 300);
scene.add(moon);

const composer = new EffectComposer(renderer);
composer.addPass(new RenderPass(scene, camera));
const bloom = new UnrealBloomPass(new THREE.Vector2(256, 256), 0.85, 0.55, 0.55);
composer.addPass(bloom);
composer.addPass(new OutputPass());

const buildingGroup = new THREE.Group();
const arcGroup = new THREE.Group();
const pulseGroup = new THREE.Group();
const beaconGroup = new THREE.Group();
scene.add(buildingGroup, arcGroup, pulseGroup, beaconGroup);

// Selection ring under the inspected building.
const selectRing = new THREE.Mesh(
  new THREE.RingGeometry(9, 11, 48),
  new THREE.MeshBasicMaterial({ color: 0xc4b5ff, transparent: true, opacity: 0.9, side: THREE.DoubleSide, depthWrite: false })
);
selectRing.rotation.x = -Math.PI / 2;
selectRing.visible = false;
scene.add(selectRing);

function setCameraFromView(viewName, target = controls.target) {
  const v = VIEWS[viewName];
  const az = controls.getAzimuthalAngle?.() ?? 0.35;
  const sph = new THREE.Spherical(v.distance, v.polar, az || 0.35);
  camera.position.copy(target).add(new THREE.Vector3().setFromSpherical(sph));
  camera.lookAt(target);
}
setCameraFromView("3d", HOME_TARGET);

function resize() {
  const w = viewport.clientWidth;
  const h = viewport.clientHeight;
  if (!w || !h) return;
  renderer.setSize(w, h, false);
  composer.setSize(w, h);
  bloom.setSize(w, h);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(viewport);
resize();

// ---------- state -------------------------------------------------------------

const state = {
  districts: [],
  districtSignature: "",
  map: null,
  nodes: new Map(),      // path -> node
  meshes: new Map(),     // path -> building mesh
  arcs: new Map(),       // "a|b" -> { curve, line, from }
  agents: new Map(),     // slug -> agent
  beacons: new Map(),    // slug -> beacon
  pulses: [],
  focus: { kind: "all", slug: null },
  query: "",
  view: "3d",
  selectedPath: null,
  editing: false,
  lastActive: null,
  tour: null,
  drawerPanel: null,
};
const pairKey = (a, b) => [a, b].sort().join("|");

// ---------- HTML labels over the canvas -------------------------------------

const labelLayer = $("labels");
const labels = []; // { el, pos, group }
const projected = new THREE.Vector3();

function addLabel(group, html, pos, className) {
  const el = document.createElement("div");
  el.className = `lbl ${className}`;
  el.innerHTML = html;
  labelLayer.appendChild(el);
  // Higher priority wins when two labels would overlap on screen.
  const priority = { "lbl-district": 5, "lbl-agent": 4, "lbl-file": 3, "lbl-place": 2, "lbl-water": 1 }[className] ?? 0;
  const entry = { el, pos: pos.clone(), group, priority, w: 0, h: 0 };
  labels.push(entry);
  return entry;
}

function clearLabels(group) {
  for (let i = labels.length - 1; i >= 0; i--) {
    if (labels[i].group === group) {
      labels[i].el.remove();
      labels.splice(i, 1);
    }
  }
}

// Map labels hide where they would sit under the HUD overlays (title, search, stats, drawer).
const OVERLAY_SELECTORS = [".vp-intro", ".vp-stats", ".vp-legend", "#drawer"];
let overlayRects = [];
let overlayFrame = 0;
function refreshOverlayRects() {
  const base = viewport.getBoundingClientRect();
  overlayRects = OVERLAY_SELECTORS.flatMap((sel) => {
    const el = viewport.querySelector(sel);
    if (!el || el.hidden || el.offsetParent === null) return [];
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) return [];
    return [{ x0: r.left - base.left - 6, y0: r.top - base.top - 6, x1: r.right - base.left + 6, y1: r.bottom - base.top + 6 }];
  });
}
const underOverlay = (x, y) => overlayRects.some((r) => x > r.x0 && x < r.x1 && y > r.y0 && y < r.y1);

function updateLabels() {
  const w = viewport.clientWidth;
  const h = viewport.clientHeight;
  const measure = overlayFrame % 30 === 0; // label sizes change rarely; re-measure twice a second
  if (overlayFrame++ % 15 === 0) refreshOverlayRects();

  // Pass 1: project every label; hide those off screen or under a HUD overlay.
  const candidates = [];
  for (const l of labels) {
    projected.copy(l.pos).project(camera);
    const visible = projected.z < 1 && Math.abs(projected.x) < 1.15 && Math.abs(projected.y) < 1.15;
    if (!visible) { l.el.style.opacity = "0"; continue; }
    const x = (projected.x * 0.5 + 0.5) * w;
    const y = (-projected.y * 0.5 + 0.5) * h;
    if (underOverlay(x, y - 10)) { l.el.style.opacity = "0"; continue; }
    if (measure || !l.w) { l.w = l.el.offsetWidth; l.h = l.el.offsetHeight; }
    l.el.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) translate(-50%, -100%)`;
    candidates.push({ l, x0: x - l.w / 2, x1: x + l.w / 2, y0: y - l.h, y1: y });
  }

  // Pass 2: declutter. Keep higher-priority labels; hide lower ones that would overlap them.
  candidates.sort((a, b) => b.l.priority - a.l.priority);
  const kept = [];
  for (const c of candidates) {
    const clash = c.l.priority < 5 && kept.some((k) => c.x0 < k.x1 && c.x1 > k.x0 && c.y0 < k.y1 && c.y1 > k.y0);
    if (clash) { c.l.el.style.opacity = "0"; continue; }
    kept.push(c);
    c.l.el.style.opacity = c.l.dim ? "0.25" : "1";
  }
}

// ---------- the map -----------------------------------------------------------

function ensureMap(districts) {
  const signature = JSON.stringify(districts.map((d) => [d.slug, d.anchor_x, d.anchor_z, d.radius, d.color]));
  if (signature === state.districtSignature && state.map) return;
  state.districtSignature = signature;
  state.map?.dispose();
  clearLabels("map");
  state.map = buildGotham(scene, districts, { anisotropy: renderer.capabilities.getMaxAnisotropy() });
  for (const l of state.map.labels) {
    if (l.kind === "district") {
      const entry = addLabel("map", `<b>${esc(l.text)}</b><small style="color:${esc(l.color)}">${esc(l.sub)}</small>`, l.pos, "lbl-district");
      entry.slug = l.slug;
    } else if (l.kind === "place") {
      addLabel("map", `<b>${esc(l.text)}</b>${l.sub ? `<small>${esc(l.sub)}</small>` : ""}`, l.pos, "lbl-place");
    } else {
      addLabel("map", esc(l.text), l.pos, "lbl-water");
    }
  }
}

// ---------- buildings ---------------------------------------------------------

const boxGeometry = new THREE.BoxGeometry(1, 1, 1).translate(0, 0.5, 0);
const edgeGeometry = new THREE.EdgesGeometry(boxGeometry);

function glowFor(node) {
  return 0.08 + 1.1 * recency(node) + 0.03 * Math.min(node.degree || 0, 10) + 0.02 * Math.min(node.access_count || 0, 10);
}

function districtColor(slug) {
  return state.districts.find((d) => d.slug === slug)?.color ?? "#7dd3fc";
}

function buildBuildings() {
  for (const mesh of state.meshes.values()) {
    buildingGroup.remove(mesh);
    mesh.material.dispose();
    mesh.children.forEach((c) => c.material.dispose());
  }
  state.meshes.clear();

  for (const node of state.nodes.values()) {
    const color = new THREE.Color(districtColor(node.district_slug));
    const material = new THREE.MeshStandardMaterial({
      color: 0x0e131a,
      emissive: color,
      emissiveIntensity: glowFor(node),
      roughness: 0.45,
      metalness: 0.6,
      transparent: true,
    });
    const mesh = new THREE.Mesh(boxGeometry, material);
    mesh.scale.set(7, Math.max(2, node.height), 7);
    mesh.position.set(node.x, LAND_Y, node.z);
    mesh.userData.path = node.path;
    const edges = new THREE.LineSegments(
      edgeGeometry,
      new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.25 + 0.6 * recency(node) })
    );
    mesh.add(edges);
    buildingGroup.add(mesh);
    state.meshes.set(node.path, mesh);
  }
}

function topOf(node) {
  return new THREE.Vector3(node.x, LAND_Y + Math.max(2, node.height), node.z);
}

function buildArcs(links) {
  for (const arc of state.arcs.values()) {
    arcGroup.remove(arc.line);
    arc.line.geometry.dispose();
    arc.line.material.dispose();
  }
  state.arcs.clear();
  for (const link of links) {
    if (!link.target_path || link.source_path === link.target_path) continue;
    const a = state.nodes.get(link.source_path);
    const b = state.nodes.get(link.target_path);
    if (!a || !b) continue;
    const start = topOf(a).add(new THREE.Vector3(0, 1.5, 0));
    const end = topOf(b).add(new THREE.Vector3(0, 1.5, 0));
    const mid = start.clone().lerp(end, 0.5);
    mid.y = Math.max(start.y, end.y) + 14 + start.distanceTo(end) * 0.16;
    const curve = new THREE.QuadraticBezierCurve3(start, mid, end);
    const line = new THREE.Line(
      new THREE.BufferGeometry().setFromPoints(curve.getPoints(56)),
      new THREE.LineBasicMaterial({ color: 0xa48bff, transparent: true, opacity: 0.35 })
    );
    arcGroup.add(line);
    state.arcs.set(pairKey(link.source_path, link.target_path), { curve, line, from: link.source_path });
  }
}

const pulseGeometry = new THREE.SphereGeometry(2, 14, 14);
function firePulse(sourcePath, targetPath) {
  const arc = state.arcs.get(pairKey(sourcePath, targetPath));
  if (!arc) return;
  const mesh = new THREE.Mesh(pulseGeometry, new THREE.MeshBasicMaterial({ color: 0xf1ecff }));
  pulseGroup.add(mesh);
  state.pulses.push({ mesh, curve: arc.curve, t: 0, speed: 0.6, reverse: arc.from !== sourcePath });
  arc.line.material.opacity = 0.9; // the arc flares, then fades back in the loop
  arc.flare = 1;
}

// ---------- agents ------------------------------------------------------------

const haloTexture = radialTexture("rgba(255,255,255,1)", "rgba(255,255,255,0)");

function makeBeacon(agent) {
  const color = new THREE.Color(agent.color || "#ffd60a");
  const group = new THREE.Group();
  const orb = new THREE.Mesh(
    new THREE.SphereGeometry(3.2, 20, 20),
    new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 2.2 })
  );
  const halo = new THREE.Sprite(new THREE.SpriteMaterial({
    map: haloTexture, color, transparent: true, opacity: 0.55, blending: THREE.AdditiveBlending, depthWrite: false,
  }));
  halo.scale.set(26, 26, 1);
  const ring = new THREE.Mesh(
    new THREE.TorusGeometry(6.5, 0.45, 8, 48),
    new THREE.MeshBasicMaterial({ color: STATUS_COLOR[agent.status] ?? STATUS_COLOR.idle })
  );
  ring.rotation.x = Math.PI / 2;
  const tether = new THREE.Mesh(
    new THREE.CylinderGeometry(0.25, 0.25, 1, 6).translate(0, -0.5, 0),
    new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.45 })
  );
  group.add(orb, halo, ring, tether);
  beaconGroup.add(group);
  const label = addLabel("agents", "", new THREE.Vector3(), "lbl-agent");
  return { group, orb, halo, ring, tether, label, target: new THREE.Vector3(), groundY: LAND_Y, status: agent.status };
}

function parkingSpot(index, total) {
  // Agents with no file wait around Wayne Tower's district.
  const center = state.map?.districtTargets.get("midtown")?.center ?? HOME_TARGET;
  const angle = (index / Math.max(total, 1)) * Math.PI * 2;
  return new THREE.Vector3(center.x + Math.cos(angle) * 46, LAND_Y + 46, center.z + Math.sin(angle) * 46);
}

function upsertAgent(agent, index = 0, total = 1) {
  const merged = { ...(state.agents.get(agent.slug) || {}), ...agent };
  state.agents.set(agent.slug, merged);
  let beacon = state.beacons.get(agent.slug);
  if (!beacon) {
    beacon = makeBeacon(merged);
    state.beacons.set(agent.slug, beacon);
  }
  const node = merged.node ? state.nodes.get(merged.node) : null;
  if (node) {
    beacon.target.copy(topOf(node)).add(new THREE.Vector3(0, 24, 0));
    beacon.groundY = LAND_Y + Math.max(2, node.height);
  } else {
    beacon.target.copy(parkingSpot(index, total));
    beacon.groundY = LAND_Y;
  }
  beacon.status = merged.status;
  beacon.ring.material.color.setHex(STATUS_COLOR[merged.status] ?? STATUS_COLOR.idle);
  beacon.label.el.innerHTML = `<i style="background:radial-gradient(circle at 35% 35%, #fff, ${esc(merged.color || "#ffd60a")})"></i>${esc(merged.name || merged.slug)} <em class="status-${esc(merged.status)}">${esc(merged.status)}</em>`;
  if (beacon.group.position.lengthSq() === 0) beacon.group.position.copy(beacon.target);
}

// Agents on the same building fan out in a small circle so their beacons do not overlap.
function spreadBeacons() {
  const byNode = new Map();
  for (const [slug, agent] of state.agents) {
    if (!agent.node || !state.nodes.has(agent.node)) continue;
    if (!byNode.has(agent.node)) byNode.set(agent.node, []);
    byNode.get(agent.node).push(slug);
  }
  for (const [path, slugs] of byNode) {
    const base = topOf(state.nodes.get(path)).add(new THREE.Vector3(0, 24, 0));
    slugs.sort().forEach((slug, i) => {
      const beacon = state.beacons.get(slug);
      if (!beacon) return;
      if (slugs.length === 1) { beacon.target.copy(base); return; }
      const angle = (i / slugs.length) * Math.PI * 2;
      beacon.target.set(base.x + Math.cos(angle) * 16, base.y + i * 6, base.z + Math.sin(angle) * 16);
    });
  }
}

function syncAgents(agents) {
  for (const b of state.beacons.values()) beaconGroup.remove(b.group);
  state.beacons.clear();
  state.agents.clear();
  clearLabels("agents");
  agents.forEach((a, i) => upsertAgent(a, i, agents.length));
  spreadBeacons();
  if (!state.lastActive && agents.length) {
    const sorted = [...agents].sort((a, b) => Date.parse(b.last_seen_at || 0) - Date.parse(a.last_seen_at || 0));
    state.lastActive = sorted[0].slug;
  }
}

// ---------- focus, filter, highlight ------------------------------------------

function recentNodes() {
  const cutoff = Date.now() - RECENT_WINDOW_MS;
  return [...state.nodes.values()].filter((n) => touchedAt(n) >= cutoff).sort((a, b) => touchedAt(b) - touchedAt(a));
}

function matches(node) {
  const f = state.focus;
  if (f.kind === "district" && node.district_slug !== f.slug) return false;
  if (f.kind === "recent" && touchedAt(node) < Date.now() - RECENT_WINDOW_MS) return false;
  if (!state.query) return true;
  const hay = `${node.path} ${node.title} ${(node.tags || []).join(" ")}`.toLowerCase();
  return hay.includes(state.query);
}

function applyHighlight() {
  for (const [path, mesh] of state.meshes) {
    const node = state.nodes.get(path);
    const on = matches(node);
    mesh.material.opacity = on ? 1 : 0.12;
    mesh.material.emissiveIntensity = on ? glowFor(node) : 0.02;
    mesh.children[0].material.opacity = on ? 0.25 + 0.6 * recency(node) : 0.05;
  }
  for (const l of labels) {
    if (l.group === "map" && l.slug) l.dim = state.focus.kind === "district" && l.slug !== state.focus.slug;
    if (l.group === "files") l.dim = !matches(state.nodes.get(l.path) || {});
  }
}

// ---------- HUD rendering ------------------------------------------------------

function renderTabs() {
  const recent = recentNodes().length;
  const tabs = [
    { kind: "all", label: "All", icon: "i-map", n: state.nodes.size },
    ...state.districts.map((d) => ({
      kind: "district", slug: d.slug, label: d.name.replace(/\s*\(.*\)$/, ""), color: d.color,
      n: [...state.nodes.values()].filter((n) => n.district_slug === d.slug).length,
    })),
    { kind: "recent", label: "Recent", icon: "i-clock", n: recent },
  ];
  $("tabs").innerHTML = tabs.map((t) => {
    const selected = state.focus.kind === t.kind && (t.kind !== "district" || state.focus.slug === t.slug);
    const lead = t.color ? `<span class="swatch" style="background:${esc(t.color)}"></span>` : `<svg class="ico"><use href="#${t.icon}"/></svg>`;
    return `<button class="tab" role="tab" aria-selected="${selected}" data-kind="${t.kind}" data-slug="${esc(t.slug || "")}">${lead}${esc(t.label)}<span class="n">${t.n}</span></button>`;
  }).join("");

}

function setText(id, text) {
  const el = $(id);
  if (el) el.textContent = text;
}

function renderCounts() {
  const recent = recentNodes();
  setText("n-nodes", state.nodes.size);
  setText("n-links", state.arcs.size);
  setText("n-agents", state.agents.size);
  setText("nav-agents", state.agents.size);
  setText("nav-recent", recent.length);
  setText("recent-pill", `${recent.length} recent file${recent.length === 1 ? "" : "s"}`);
  setText("subtitle", `${state.nodes.size} files`);
  setText("feed-sub", `${state.districts.length} districts · ${state.nodes.size} buildings · ${state.arcs.size} links`);
}

function renderRoster() {
  const agents = [...state.agents.values()].sort((a, b) => (a.name || "").localeCompare(b.name || ""));
  $("roster").innerHTML = agents.map((a) => `
    <li data-agent="${esc(a.slug)}">
      <span class="orb" style="background:radial-gradient(circle at 35% 35%, #fff, ${esc(a.color || "#ffd60a")} 60%); box-shadow:0 0 14px ${esc(a.color || "#ffd60a")}"></span>
      <span class="main-line"><b>${esc(a.name)}</b><small>${esc([a.provider, a.role || "agent"].filter(Boolean).join(" · "))} · ${esc(a.node && a.node === a.config_path ? "at home" : a.node || "waiting at Wayne Tower")}</small></span>
      <span class="tag status-${esc(a.status)}">${esc(a.status)}</span>
    </li>`).join("") || '<li class="empty">No agents yet. Register one with the Python client or POST /api/agents/.</li>';
}

function renderRecent() {
  $("recent-list").innerHTML = recentNodes().slice(0, 40).map((n) => `
    <li data-path="${esc(n.path)}">
      <span class="orb" style="width:10px;height:10px;border-radius:3px;background:${esc(districtColor(n.district_slug))}"></span>
      <span class="main-line"><b>${esc(n.title)}</b><small>${esc(n.path)}</small></span>
      <span class="tag">${esc(timeAgo(new Date(touchedAt(n)).toISOString()))}</span>
    </li>`).join("") || '<li class="empty">Nothing touched in the last 7 days.</li>';
}

function renderFileLabels() {
  clearLabels("files");
  const picks = recentNodes().slice(0, FILE_LABELS);
  const fill = [...state.nodes.values()].sort((a, b) => (b.degree || 0) - (a.degree || 0));
  for (const n of fill) {
    if (picks.length >= Math.min(FILE_LABELS, state.nodes.size)) break;
    if (!picks.includes(n)) picks.push(n);
  }
  for (const n of picks) {
    const entry = addLabel("files", esc(n.title.length > 24 ? `${n.title.slice(0, 23)}…` : n.title), topOf(n).add(new THREE.Vector3(0, 7, 0)), "lbl-file");
    entry.path = n.path;
  }
}

function renderChip() {
  hud?.lastActiveChanged(state.lastActive);
  const agent = state.agents.get(state.lastActive);
  const chip = $("agent-chip");
  if (!chip) return; // the Batcomputer layout shows the agent dossier instead
  if (!agent) { chip.hidden = true; return; }
  chip.hidden = false;
  $("chip-orb").style.background = `radial-gradient(circle at 35% 35%, #fff, ${agent.color || "#a48bff"} 55%, #1b1430)`;
  $("chip-orb").style.boxShadow = `0 0 18px ${agent.color || "#a48bff"}`;
  $("chip-name").innerHTML = `${esc(agent.name)}<em>${esc(agent.status)}</em>`;
  $("chip-dot").style.background = `#${(STATUS_COLOR[agent.status] ?? STATUS_COLOR.idle).toString(16).padStart(6, "0")}`;
}

function renderHud() {
  renderTabs();
  renderCounts();
  renderRoster();
  renderRecent();
  renderChip();
  applyHighlight();
  hud?.render();
}

function logEvent(html) {
  const ol = $("log");
  const li = document.createElement("li");
  li.innerHTML = `<span class="t">${hhmmss()}</span>${html}`;
  ol.prepend(li);
  while (ol.children.length > 150) ol.lastElementChild.remove();
  const box = ol.closest(".terminal");
  if (box) box.scrollTop = box.scrollHeight; // keep the newest line in view, next to the prompt
}

// ---------- load a full snapshot ------------------------------------------------

function loadSnapshot(snap) {
  state.districts = snap.districts || [];
  ensureMap(state.districts);

  state.nodes.clear();
  const degree = new Map();
  for (const link of snap.links || []) {
    degree.set(link.source_path, (degree.get(link.source_path) || 0) + 1);
    if (link.target_path) degree.set(link.target_path, (degree.get(link.target_path) || 0) + 1);
  }
  for (const n of snap.nodes || []) state.nodes.set(n.path, { ...n, degree: degree.get(n.path) || 0 });

  buildBuildings();
  buildArcs(snap.links || []);
  syncAgents(snap.agents || []);
  renderFileLabels();
  renderHud();
  if (state.selectedPath) {
    if (state.nodes.has(state.selectedPath)) openInspector(state.selectedPath, { keepEditing: true, fly: false });
    else selectRing.visible = false;
  }
}

let refreshTimer = null;
function scheduleRefresh() {
  clearTimeout(refreshTimer);
  refreshTimer = setTimeout(async () => {
    try { loadSnapshot(await api("/api/graph/")); hud?.setApi(true); } catch (e) { hud?.setApi(false); logEvent(`<b>refresh failed</b> ${esc(e.message)}`); }
  }, 350);
}

// ---------- live events -----------------------------------------------------------

function agentFromPayload(p, node) {
  return { slug: p.agent, name: p.name, color: p.color, role: p.role, status: p.status, node, x: p.x, z: p.z, last_seen_at: p.last_seen_at };
}

function handleEvent({ event, payload: p = {} }) {
  hud?.onEvent(event, p);
  comms?.onEvent(event, p);
  switch (event) {
    case "graph.sync":
      if (p.districts) loadSnapshot(p); else scheduleRefresh(); // full_scan sends only a summary
      break;
    case "file.updated":
      logEvent(`<b>file</b> updated <span class="p">${esc(p.path)}</span>`);
      scheduleRefresh();
      break;
    case "file.deleted":
      logEvent(`<b>file</b> deleted <span class="p">${esc(p.path)}</span>`);
      scheduleRefresh();
      break;
    case "agent.registered":
      logEvent(`<b>${esc(p.name)}</b> arrived in Gotham`);
      scheduleRefresh();
      break;
    case "agent.moved":
      upsertAgent(agentFromPayload(p, p.to));
      spreadBeacons();
      if (p.from && p.to) firePulse(p.from, p.to);
      state.lastActive = p.agent;
      renderRoster(); renderChip();
      break;
    case "agent.status":
      upsertAgent(agentFromPayload(p, p.node));
      state.lastActive = p.agent;
      renderRoster(); renderChip();
      break;
    case "agent.event": {
      const who = state.agents.get(p.agent)?.name || p.agent;
      const where = p.path ? ` <span class="p">${esc(p.path)}</span>` : "";
      logEvent(`<b>${esc(who)}</b> ${esc(p.kind)}${where}${p.message ? ` — ${esc(p.message)}` : ""}`);
      if (p.path && state.nodes.has(p.path) && ["read", "write", "execute"].includes(p.kind)) {
        // Brighten the building now; the next snapshot brings the exact numbers.
        const node = state.nodes.get(p.path);
        node.last_accessed_at = new Date().toISOString();
        node.access_count = (node.access_count || 0) + 1;
        applyHighlight();
      }
      break;
    }
    case "link.pulsed":
      firePulse(p.source, p.target);
      break;
    default:
      break;
  }
}

let socket = null;
let retryDelay = 500;
function setConnected(ok) {
  $("conn-dot").classList.toggle("on", ok);
  $("conn-text").textContent = ok ? "live" : "reconnecting";
  hud?.setSocket(ok);
}
function connectSocket() {
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  const tokenQuery = API_TOKEN ? `?token=${encodeURIComponent(API_TOKEN)}` : "";
  socket = new WebSocket(`${scheme}://${window.location.host}${WS_PATH}${tokenQuery}`);
  socket.onopen = () => { setConnected(true); retryDelay = 500; };
  socket.onmessage = (e) => {
    try { handleEvent(JSON.parse(e.data)); } catch (err) { console.error("bad city event", err); }
  };
  socket.onclose = () => {
    setConnected(false);
    setTimeout(connectSocket, retryDelay);
    retryDelay = Math.min(retryDelay * 2, 8000);
  };
}

// ---------- camera moves ------------------------------------------------------------

let flight = null;
function flyTo(target, distance, polar = null, duration = 1.3) {
  const fromTarget = controls.target.clone();
  const fromPos = camera.position.clone();
  const offset = camera.position.clone().sub(controls.target);
  const sph = new THREE.Spherical().setFromVector3(offset);
  sph.radius = distance ?? sph.radius;
  if (polar !== null) sph.phi = polar;
  const toTarget = target.clone();
  const toPos = toTarget.clone().add(new THREE.Vector3().setFromSpherical(sph));
  flight = { t: 0, duration, fromTarget, fromPos, toTarget, toPos };
}

function flyToNode(node) {
  flyTo(new THREE.Vector3(node.x, LAND_Y + node.height * 0.4, node.z), 320, Math.min(camera.position.clone().sub(controls.target).angleTo(new THREE.Vector3(0, 1, 0)), 1.05));
}

function flyToDistrict(slug) {
  const t = state.map?.districtTargets.get(slug);
  if (t) flyTo(t.center, t.radius * 3.2, state.view === "map" ? VIEWS.map.polar : 0.9);
}

function resetView() {
  stopTour();
  flyTo(HOME_TARGET, VIEWS[state.view].distance, VIEWS[state.view].polar);
}

// Explore: a slow tour that visits each district in turn.
function startTour() {
  const order = state.districts.map((d) => d.slug);
  if (!order.length) return;
  let i = 0;
  const step = () => { flyToDistrict(order[i % order.length]); i++; };
  step();
  state.tour = setInterval(step, 7000);
  controls.autoRotate = true;
  $("explore-btn").setAttribute("aria-pressed", "true");
}
function stopTour() {
  if (state.tour) clearInterval(state.tour);
  state.tour = null;
  $("explore-btn").setAttribute("aria-pressed", "false");
}

// ---------- hover and click ------------------------------------------------------------

const raycaster = new THREE.Raycaster();
const pointer = new THREE.Vector2();
const hover = $("hover");
let downAt = null;

function pointerToNdc(e) {
  const rect = canvas.getBoundingClientRect();
  pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
  pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
  return rect;
}

function pickBuilding() {
  raycaster.setFromCamera(pointer, camera);
  return raycaster.intersectObjects([...state.meshes.values()], false)[0];
}

canvas.addEventListener("pointermove", (e) => {
  const rect = pointerToNdc(e);
  const hit = pickBuilding();
  if (!hit) { hover.hidden = true; canvas.style.cursor = ""; return; }
  const node = state.nodes.get(hit.object.userData.path);
  if (!node) return;
  canvas.style.cursor = "pointer";
  const district = state.districts.find((d) => d.slug === node.district_slug);
  hover.hidden = false;
  hover.innerHTML = `
    <div class="h-title">${esc(node.title)}</div>
    <div class="h-sub">${esc(node.path)}</div>
    <div class="h-sub">${esc(district ? district.name : "unassigned")} · ${node.access_count} reads · ${node.degree} links · ${esc(timeAgo(touchedAt(node) ? new Date(touchedAt(node)).toISOString() : null))}</div>`;
  hover.style.left = `${Math.min(e.clientX - rect.left + 16, rect.width - 290)}px`;
  hover.style.top = `${e.clientY - rect.top + 16}px`;
});
canvas.addEventListener("pointerleave", () => { hover.hidden = true; });
canvas.addEventListener("pointerdown", (e) => { downAt = { x: e.clientX, y: e.clientY }; stopTour(); });
canvas.addEventListener("pointerup", (e) => {
  if (!downAt) return;
  const moved = Math.hypot(e.clientX - downAt.x, e.clientY - downAt.y);
  downAt = null;
  if (moved > 4) return; // a drag, not a click
  pointerToNdc(e);
  const hit = pickBuilding();
  if (hit) openInspector(hit.object.userData.path);
});

// ---------- drawer -------------------------------------------------------------------

const drawer = $("drawer");
function openDrawer(panel) {
  // Agents and telemetry live in their own monitors; highlight those instead.
  if (!drawer.querySelector(`.panel[data-panel="${panel}"]`)) {
    hud?.focusMonitor(panel);
    return;
  }
  state.drawerPanel = panel;
  drawer.hidden = false;
  if (panel === "comms") comms?.focus();
  if (panel === "vault") vaultPanel?.refresh();
  drawer.querySelectorAll(".panel").forEach((p) => { p.hidden = p.dataset.panel !== panel; });
  drawer.querySelectorAll(".drawer-tabs button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.panel === panel)));
  document.querySelectorAll(".nav-item[data-drawer]").forEach((b) => b.classList.toggle("is-active", b.dataset.drawer === panel));
  document.querySelector('.nav-item[data-action="map"]').classList.toggle("is-active", false);
}
function closeDrawer() {
  drawer.hidden = true;
  state.drawerPanel = null;
  document.querySelectorAll(".nav-item[data-drawer]").forEach((b) => b.classList.remove("is-active"));
  document.querySelector('.nav-item[data-action="map"]').classList.add("is-active");
  if (state.editing) setEditing(false);
}
drawer.querySelector(".drawer-tabs").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-panel]");
  if (b) openDrawer(b.dataset.panel);
});
$("drawer-close").addEventListener("click", () => { closeDrawer(); selectRing.visible = false; state.selectedPath = null; });

$("roster").addEventListener("click", (e) => {
  const li = e.target.closest("li[data-agent]");
  if (!li) return;
  const agent = state.agents.get(li.dataset.agent);
  const node = agent?.node && state.nodes.get(agent.node);
  if (node) flyToNode(node);
  // Talk to them: crew agents directly, Alfred as the orchestrator.
  openDrawer("comms");
  comms?.talkTo(agent?.slug === "local-alfred" ? "alfred" : agent?.slug);
});
$("recent-list").addEventListener("click", (e) => {
  const li = e.target.closest("li[data-path]");
  if (li) openInspector(li.dataset.path);
});

// ---------- inspector and editor -----------------------------------------------------

const insp = {
  empty: $("insp-empty"), body: $("insp-body"), title: $("insp-title"), path: $("insp-path"),
  meta: $("insp-meta"), links: $("insp-links"), content: $("insp-content"), editor: $("insp-editor"),
  edit: $("insp-edit"), save: $("insp-save"), cancel: $("insp-cancel"), msg: $("insp-msg"),
};
let currentFile = null;

async function openInspector(path, { keepEditing = false, fly = true } = {}) {
  state.selectedPath = path;
  const node = state.nodes.get(path);
  if (node) {
    selectRing.position.set(node.x, LAND_Y + 0.6, node.z);
    selectRing.visible = true;
    if (fly) flyToNode(node);
  }
  if (!(keepEditing && state.drawerPanel !== "inspector")) openDrawer("inspector");
  insp.msg.textContent = "";
  try {
    const file = await api(`/api/files/?path=${encodeURIComponent(path)}`);
    currentFile = file;
    insp.empty.hidden = true;
    insp.body.hidden = false;
    insp.title.textContent = file.title;
    insp.path.textContent = file.path;
    const district = state.districts.find((d) => d.slug === file.district);
    const rows = [
      ["District", district ? district.name : "unassigned"],
      ["Kind", file.kind],
      ["Size", `${file.size_bytes.toLocaleString()} bytes`],
      ["Reads", file.access_count],
      ["Modified", file.last_modified_at ? new Date(file.last_modified_at).toLocaleString() : "—"],
      ["Tags", file.tags.length ? file.tags.map((t) => `#${t}`).join(" ") : "none"],
    ];
    insp.meta.innerHTML = rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("");
    const out = file.links_out.map((l) => {
      const label = l.target ? `<button data-path="${esc(l.target)}">${esc(l.target)}</button>` : `<span class="unres">${esc(l.target_ref)} (unresolved)</span>`;
      return `<li><span class="k">links to</span>${label}</li>`;
    });
    const inc = file.links_in.map((l) => `<li><span class="k">linked from</span><button data-path="${esc(l.source)}">${esc(l.source)}</button></li>`);
    insp.links.innerHTML = [...out, ...inc].join("") || '<li><span class="k">no links</span></li>';
    if (!(keepEditing && state.editing)) {
      setEditing(false);
      insp.content.textContent = file.content + (file.truncated ? "\n\n… truncated" : "");
    }
  } catch (err) {
    insp.msg.textContent = err.message;
  }
}

function setEditing(on) {
  state.editing = on;
  insp.content.hidden = on;
  insp.editor.hidden = !on;
  insp.edit.hidden = on;
  insp.save.hidden = !on;
  insp.cancel.hidden = !on;
  if (on && currentFile) insp.editor.value = currentFile.content;
  insp.edit.disabled = Boolean(currentFile?.truncated);
  if (currentFile?.truncated) insp.msg.textContent = "This file is larger than the editor limit.";
}

insp.edit.addEventListener("click", () => setEditing(true));
insp.cancel.addEventListener("click", () => { setEditing(false); insp.msg.textContent = ""; });
insp.save.addEventListener("click", async () => {
  if (!currentFile) return;
  insp.save.disabled = true;
  insp.msg.textContent = "Saving…";
  try {
    await api(`/api/files/?path=${encodeURIComponent(currentFile.path)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content: insp.editor.value }),
    });
    insp.msg.textContent = "Saved";
    setEditing(false);
    openInspector(currentFile.path, { fly: false });
  } catch (err) {
    insp.msg.textContent = `Save failed: ${err.message}`;
  } finally {
    insp.save.disabled = false;
  }
});
insp.links.addEventListener("click", (e) => {
  const b = e.target.closest("button[data-path]");
  if (b) openInspector(b.dataset.path);
});

// ---------- command palette -------------------------------------------------------------

const palette = { el: $("palette"), input: $("palette-input"), list: $("palette-list"), items: [], index: 0 };

function paletteItems(q) {
  const query = q.trim().toLowerCase();
  const items = [];
  for (const d of state.districts) items.push({ kind: "district", title: d.name, sub: "District", slug: d.slug });
  for (const a of state.agents.values()) items.push({ kind: "agent", title: a.name, sub: `${a.status} · ${a.node || "waiting"}`, slug: a.slug });
  for (const n of state.nodes.values()) items.push({ kind: "file", title: n.title, sub: n.path, path: n.path, tags: (n.tags || []).join(" ") });
  const scored = items
    .map((it) => {
      const hay = `${it.title} ${it.sub} ${it.tags || ""}`.toLowerCase();
      const at = query ? hay.indexOf(query) : 0;
      return { it, score: at < 0 ? -1 : (it.title.toLowerCase().startsWith(query) ? 0 : 1) + at / 1000 };
    })
    .filter((x) => x.score >= 0)
    .sort((a, b) => a.score - b.score);
  return scored.slice(0, 40).map((x) => x.it);
}

function renderPalette() {
  palette.items = paletteItems(palette.input.value);
  palette.index = clamp(palette.index, 0, Math.max(palette.items.length - 1, 0));
  palette.list.innerHTML = palette.items.map((it, i) => `
    <li role="option" aria-selected="${i === palette.index}" data-i="${i}">
      <span class="kind">${esc(it.kind)}</span>
      <span class="what"><b>${esc(it.title)}</b><small>${esc(it.sub)}</small></span>
    </li>`).join("") || '<li class="empty">No matches.</li>';
  palette.list.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
}

function openPalette(prefill = "") {
  palette.el.hidden = false;
  palette.input.value = prefill;
  palette.index = 0;
  renderPalette();
  palette.input.focus();
}
function closePalette() { palette.el.hidden = true; }

function choose(it) {
  closePalette();
  if (!it) return;
  stopTour();
  if (it.kind === "file") openInspector(it.path);
  else if (it.kind === "district") setFocus({ kind: "district", slug: it.slug });
  else if (it.kind === "agent") {
    const agent = state.agents.get(it.slug);
    const node = agent?.node && state.nodes.get(agent.node);
    if (node) { flyToNode(node); openInspector(node.path, { fly: false }); } else openDrawer("agents");
  }
}

palette.input.addEventListener("input", () => { palette.index = 0; renderPalette(); });
palette.input.addEventListener("keydown", (e) => {
  if (e.key === "ArrowDown") { palette.index++; renderPalette(); e.preventDefault(); }
  else if (e.key === "ArrowUp") { palette.index--; renderPalette(); e.preventDefault(); }
  else if (e.key === "Enter") { choose(palette.items[palette.index]); e.preventDefault(); }
  else if (e.key === "Escape") closePalette();
});
palette.list.addEventListener("click", (e) => {
  const li = e.target.closest("li[data-i]");
  if (li) choose(palette.items[Number(li.dataset.i)]);
});
palette.el.addEventListener("click", (e) => { if (e.target === palette.el) closePalette(); });
$("palette-btn").addEventListener("click", () => openPalette());
$("side-search").addEventListener("focus", (e) => { e.target.blur(); openPalette(e.target.value); });
if (/Mac|iPhone|iPad/.test(navigator.platform)) $("palette-kbd").textContent = "⌘K";

document.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openPalette(); }
  else if (e.key === "Escape") {
    if (!palette.el.hidden) closePalette();
    else if (!drawer.hidden && !state.editing) closeDrawer();
  }
});

// ---------- tabs, nav, controls ----------------------------------------------------------

function setFocus(focus) {
  state.focus = focus;
  renderTabs();
  applyHighlight();
  if (focus.kind === "district") flyToDistrict(focus.slug);
  if (focus.kind === "recent") openDrawer("recent");
  if (focus.kind === "all") resetView();
}

$("tabs").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-kind]");
  if (!b) return;
  stopTour();
  setFocus({ kind: b.dataset.kind, slug: b.dataset.slug || null });
});

$("nav").addEventListener("click", (e) => {
  const b = e.target.closest(".nav-item");
  if (!b) return;
  document.getElementById("app").classList.remove("nav-open");
  if (b.dataset.action === "map") { closeDrawer(); setFocus({ kind: "all", slug: null }); }
  else if (b.dataset.action === "palette") openPalette();
  else if (b.dataset.action === "explore") (state.tour ? stopTour() : startTour());
  else if (b.dataset.drawer) openDrawer(b.dataset.drawer);
  else if (b.dataset.district) { stopTour(); setFocus({ kind: "district", slug: b.dataset.district }); }
});

$("menu-btn")?.addEventListener("click", () => document.getElementById("app").classList.toggle("nav-open"));
$("scrim")?.addEventListener("click", () => document.getElementById("app").classList.remove("nav-open"));

$("filter").addEventListener("input", (e) => {
  state.query = e.target.value.trim().toLowerCase();
  applyHighlight();
});
$("filter").addEventListener("keydown", (e) => {
  if (e.key !== "Enter") return;
  const first = [...state.nodes.values()].find(matches);
  if (first) openInspector(first.path);
});

$("explore-btn").addEventListener("click", () => (state.tour ? stopTour() : startTour()));

function setOrbit(on) {
  controls.autoRotate = on;
  $("orbit-btn").innerHTML = `<svg class="ico"><use href="#${on ? "i-pause" : "i-play"}"/></svg>`;
  $("orbit-btn").setAttribute("aria-label", on ? "Pause orbit" : "Resume orbit");
}
$("orbit-btn").addEventListener("click", () => setOrbit(!controls.autoRotate));

function dolly(factor) {
  const offset = camera.position.clone().sub(controls.target).multiplyScalar(factor);
  const len = clamp(offset.length(), controls.minDistance, controls.maxDistance);
  offset.setLength(len);
  flyTo(controls.target.clone(), len, null, 0.45);
}
$("zoom-in").addEventListener("click", () => dolly(0.7));
$("zoom-out").addEventListener("click", () => dolly(1.4));
$("reset-btn").addEventListener("click", () => { state.focus = { kind: "all", slug: null }; renderTabs(); applyHighlight(); resetView(); });

$("view-toggle").addEventListener("click", () => {
  state.view = state.view === "3d" ? "map" : "3d";
  $("view-label").textContent = state.view === "3d" ? "3D" : "Map";
  flyTo(controls.target.clone(), VIEWS[state.view].distance, VIEWS[state.view].polar, 1.1);
});

$("fullscreen-btn").addEventListener("click", () => {
  const card = $("card");
  if (document.fullscreenElement) document.exitFullscreen?.();
  else card.requestFullscreen?.();
});

$("agent-chip")?.addEventListener("click", () => {
  openDrawer("agents");
  const agent = state.agents.get(state.lastActive);
  const node = agent?.node && state.nodes.get(agent.node);
  if (node) flyToNode(node);
});

// ---------- animation loop ----------------------------------------------------------------

const clock = new THREE.Clock();
const compassSvg = document.querySelector("#compass svg");
const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

function animate() {
  const dt = Math.min(clock.getDelta(), 0.05);
  const t = clock.elapsedTime;

  if (flight) {
    flight.t = Math.min(1, flight.t + dt / flight.duration);
    const k = easeInOut(flight.t);
    controls.target.lerpVectors(flight.fromTarget, flight.toTarget, k);
    camera.position.lerpVectors(flight.fromPos, flight.toPos, k);
    if (flight.t >= 1) flight = null;
  }

  state.map?.update(t, dt);

  for (const beacon of state.beacons.values()) {
    beacon.group.position.lerp(beacon.target, 1 - Math.exp(-dt * 2.5));
    beacon.orb.position.y = Math.sin(t * 2 + beacon.group.position.x) * 1.2;
    beacon.ring.rotation.z += dt * (beacon.status === "idle" ? 0.5 : 2.2);
    const pulse = beacon.status === "error" ? 0.5 + 0.5 * Math.sin(t * 8) : 0.5 + 0.15 * Math.sin(t * 2.4);
    beacon.halo.material.opacity = 0.35 + pulse * 0.4;
    const drop = Math.max(beacon.group.position.y - beacon.groundY, 0.1);
    beacon.tether.scale.set(1, drop, 1);
    beacon.label.pos.copy(beacon.group.position).add(new THREE.Vector3(0, 12, 0));
  }

  for (let i = state.pulses.length - 1; i >= 0; i--) {
    const p = state.pulses[i];
    p.t += dt * p.speed;
    const u = p.reverse ? 1 - Math.min(p.t, 1) : Math.min(p.t, 1);
    p.mesh.position.copy(p.curve.getPoint(u));
    if (p.t >= 1) {
      pulseGroup.remove(p.mesh);
      p.mesh.material.dispose();
      state.pulses.splice(i, 1);
    }
  }
  for (const arc of state.arcs.values()) {
    if (arc.flare) {
      arc.flare = Math.max(0, arc.flare - dt * 0.6);
      arc.line.material.opacity = 0.35 + 0.55 * arc.flare;
    }
  }

  if (selectRing.visible) {
    selectRing.rotation.z += dt * 0.8;
    selectRing.material.opacity = 0.6 + 0.3 * Math.sin(t * 3);
  }

  controls.update();
  compassSvg.style.transform = `rotate(${THREE.MathUtils.radToDeg(controls.getAzimuthalAngle()).toFixed(1)}deg)`;
  updateLabels();
  hud?.frame(t);
  composer.render();
  requestAnimationFrame(animate);
}

const comms = initComms({
  token: API_TOKEN,
  onLog: logEvent,
  onSignal: () => hud.onEvent("comms", {}),
});

// ---------- boot -------------------------------------------------------------------------

// ---------- Batcomputer HUD ----------------------------------------------------------------

function focusAgent(slug) {
  const agent = state.agents.get(slug);
  const node = agent?.node && state.nodes.get(agent.node);
  if (node) { flyToNode(node); openInspector(node.path, { fly: false }); }
  else flyToDistrict("midtown");
}

const hud = createHud({
  state,
  bloom,
  controls,
  api,
  recentNodes,
  onDistrict: (slug) => { stopTour(); setFocus({ kind: "district", slug }); },
  onOpenFile: (path) => openInspector(path),
  onAgent: focusAgent,
});

// ---------- boot -------------------------------------------------------------------------

const vaultPanel = createVaultPanel({ api, openPanel: openDrawer, onLog: logEvent });

(async function boot() {
  connectSocket();
  try {
    loadSnapshot(await api("/api/graph/"));
    hud.setApi(true);
    vaultPanel.openIfNotChosen();
  } catch (err) {
    hud.setApi(false);
    logEvent(`<b>Could not load the city</b> ${esc(err.message)}`);
  }
  animate();
})();
