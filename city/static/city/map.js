// The Gotham City night map: islands, streets, river, bridges, traffic and lights.
//
// Geography follows the classic Gotham map (docs/design/reference-gotham-city-map.webp):
// Old Gotham in the south, Somerset in the middle, Burnley in the north, New Gotham to
// the east, Arkham Island in the Gotham River, and the mainland (Bristol, Burnside) west.
// The four memory districts sit on four of those islands; their positions come from the
// server, so the islands are drawn around each district's anchor and radius.
//
// World units: x = east, z = south (north is -z), y = up.
import * as THREE from "three";

export const LAND_Y = 4;

const BOUNDS = { minX: -1100, maxX: 1100, minZ: -1100, maxZ: 1100 };
const TEX_SIZE = 4096;
const S = TEX_SIZE / (BOUNDS.maxX - BOUNDS.minX); // texture pixels per world unit

// Map flavour for each memory district: which Gotham island it is, and its shape.
export const DISTRICT_FLAVOUR = {
  midtown: { place: "Old Gotham", sx: 1.75, sz: 1.2, seed: 3, angle: -0.08 },
  narrows: { place: "Somerset", sx: 1.8, sz: 1.15, seed: 7, angle: 0.05 },
  docks: { place: "New Gotham · Port Adams", sx: 1.15, sz: 1.6, seed: 11, angle: 0.12 },
  arkham: { place: "Asylum", sx: 1.2, sz: 1.3, seed: 5, angle: 0.3 },
};
const DEFAULT_FLAVOUR = { place: "", sx: 1.3, sz: 1.3, seed: 23, angle: 0 };

// Islands with no memory district: scenery, so the map reads as Gotham.
const SCENERY_ISLANDS = [
  { id: "burnley", name: "Burnley", sub: "Diamond District", cx: 110, cz: -340, rx: 270, rz: 125, seed: 2, angle: -0.06 },
  { id: "amusement", name: "Amusement Mile", cx: -330, cz: -560, rx: 90, rz: 70, seed: 13, angle: 0.4 },
  { id: "tricorner", name: "Tricorner Island", cx: -160, cz: 600, rx: 80, rz: 70, seed: 17, angle: 0.2 },
  { id: "blackgate", name: "Blackgate Island", sub: "Penitentiary", cx: 330, cz: 590, rx: 70, rz: 45, seed: 19, angle: -0.3 },
];

const BRIDGES = [
  ["mainland", "burnley"], ["mainland", "narrows"], ["mainland", "midtown"],
  ["burnley", "narrows"], ["narrows", "midtown"], ["narrows", "docks"],
  ["midtown", "docks"], ["narrows", "arkham"], ["midtown", "tricorner"],
  ["midtown", "blackgate"], ["burnley", "amusement"],
];

const WATER_LABELS = [
  { text: "Gotham River", x: -420, z: 140 },
  { text: "Atlantic Ocean", x: 760, z: 720 },
  { text: "Sprang River", x: 330, z: -170 },
];

const PALETTE = {
  land: "#1d2025",
  lot: ["#23272d", "#262a31", "#20242a"],
  street: "rgba(120,130,145,0.16)",
  avenue: "rgba(150,160,175,0.26)",
  park: "#17372b",
  parkEdge: "#25583f",
  coast: "#3a4049",
  highway: "rgba(205,214,226,0.55)",
  side: 0x0d0f12,
};

// ---------- small helpers ---------------------------------------------------

function rng(seed) {
  // mulberry32: tiny deterministic PRNG, so the city looks the same every launch.
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function islandPolygon(cx, cz, rx, rz, angle, seed, n = 120) {
  const r = rng(seed);
  const phases = [r() * 6.28, r() * 6.28, r() * 6.28];
  const pts = [];
  for (let i = 0; i < n; i++) {
    const t = (i / n) * Math.PI * 2;
    const wobble = 1 +
      0.035 * Math.sin(3 * t + phases[0]) +
      0.025 * Math.sin(5 * t + phases[1]) +
      0.015 * Math.sin(11 * t + phases[2]);
    const lx = Math.cos(t) * rx * wobble;
    const lz = Math.sin(t) * rz * wobble;
    pts.push({
      x: cx + lx * Math.cos(angle) - lz * Math.sin(angle),
      z: cz + lx * Math.sin(angle) + lz * Math.cos(angle),
    });
  }
  return pts;
}

function mainlandPolygon() {
  const pts = [];
  for (let z = BOUNDS.minZ; z <= BOUNDS.maxZ; z += 20) {
    const x = -545 + 28 * Math.sin(z * 0.006 + 1.2) + 14 * Math.sin(z * 0.019);
    pts.push({ x, z });
  }
  pts.push({ x: BOUNDS.minX, z: BOUNDS.maxZ });
  pts.push({ x: BOUNDS.minX, z: BOUNDS.minZ });
  return pts;
}

export function pointInPolygon(x, z, poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const a = poly[i];
    const b = poly[j];
    if ((a.z > z) !== (b.z > z) && x < ((b.x - a.x) * (z - a.z)) / (b.z - a.z) + a.x) inside = !inside;
  }
  return inside;
}

function scalePolygon(poly, cx, cz, k) {
  return poly.map((p) => ({ x: cx + (p.x - cx) * k, z: cz + (p.z - cz) * k }));
}

const px = (x) => (x - BOUNDS.minX) * S;
const pz = (z) => (z - BOUNDS.minZ) * S;

function tracePath(ctx, poly) {
  ctx.beginPath();
  poly.forEach((p, i) => (i ? ctx.lineTo(px(p.x), pz(p.z)) : ctx.moveTo(px(p.x), pz(p.z))));
  ctx.closePath();
}

// ---------- the 2D map texture ----------------------------------------------

function drawLandmass(ctx, land) {
  const r = rng(land.seed * 97 + 1);
  tracePath(ctx, land.poly);
  ctx.fillStyle = PALETTE.land;
  ctx.fill();

  ctx.save();
  tracePath(ctx, land.poly);
  ctx.clip();
  ctx.translate(px(land.cx), pz(land.cz));
  ctx.rotate(land.angle);

  const span = Math.max(land.rx, land.rz) * 1.3 * S;
  const step = 14 * S;

  // City blocks: small lots inside the grid cells.
  for (let gx = -span; gx < span; gx += step) {
    for (let gz = -span; gz < span; gz += step) {
      if (r() < 0.55) {
        const pad = step * (0.14 + r() * 0.1);
        ctx.fillStyle = PALETTE.lot[(r() * PALETTE.lot.length) | 0];
        ctx.fillRect(gx + pad, gz + pad, step - pad * 2, step - pad * 2);
      }
    }
  }

  // Streets, with every fifth one an avenue.
  let k = 0;
  for (let g = -span; g <= span; g += step, k++) {
    const avenue = k % 5 === 0;
    ctx.strokeStyle = avenue ? PALETTE.avenue : PALETTE.street;
    ctx.lineWidth = avenue ? 2.6 : 1.2;
    ctx.beginPath();
    ctx.moveTo(g, -span); ctx.lineTo(g, span);
    ctx.moveTo(-span, g); ctx.lineTo(span, g);
    ctx.stroke();
  }

  // Parks: a few green patches, like Robinson Park and Grant Park.
  const parks = land.parks ?? 2;
  for (let i = 0; i < parks; i++) {
    const ang = r() * Math.PI * 2;
    const dist = 0.35 + r() * 0.35;
    const cx = Math.cos(ang) * land.rx * dist * S;
    const cz = Math.sin(ang) * land.rz * dist * S;
    const w = (18 + r() * 26) * S;
    const h = (12 + r() * 18) * S;
    ctx.fillStyle = PALETTE.park;
    ctx.strokeStyle = PALETTE.parkEdge;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.roundRect(cx - w / 2, cz - h / 2, w, h, 6 * S);
    ctx.fill();
    ctx.stroke();
  }
  ctx.restore();

  // Coastline.
  tracePath(ctx, land.poly);
  ctx.strokeStyle = PALETTE.coast;
  ctx.lineWidth = 3;
  ctx.stroke();
}

function drawHighways(ctx, loops, mainlandRoad) {
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  for (const loop of loops) {
    tracePath(ctx, loop);
    ctx.strokeStyle = PALETTE.highway;
    ctx.lineWidth = 4;
    ctx.stroke();
  }
  ctx.beginPath();
  mainlandRoad.forEach((p, i) => (i ? ctx.lineTo(px(p.x), pz(p.z)) : ctx.moveTo(px(p.x), pz(p.z))));
  ctx.strokeStyle = PALETTE.highway;
  ctx.lineWidth = 5;
  ctx.stroke();
}

// ---------- shaders ---------------------------------------------------------

const OCEAN_VERTEX = /* glsl */ `
  varying vec2 vPos;
  void main() {
    vPos = position.xy;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const OCEAN_FRAGMENT = /* glsl */ `
  uniform float uTime;
  uniform vec3 uShallow;
  uniform vec3 uDeep;
  uniform vec3 uBackground;
  varying vec2 vPos;
  void main() {
    float d = length(vPos);
    float swell = sin(vPos.x * 0.012 + uTime * 0.4) * 0.5 + sin(vPos.y * 0.010 - uTime * 0.3) * 0.5;
    // Long wavy current lines drifting across the water.
    float warp = sin(vPos.y * 0.011 + uTime * 0.25) * 2.2 + sin(vPos.x * 0.007 - uTime * 0.2) * 1.4;
    float current = sin(vPos.x * 0.035 + warp + uTime * 0.6);
    float shimmer = smoothstep(0.93, 1.0, current) * (0.5 + 0.5 * sin(vPos.y * 0.02 + uTime));
    vec3 col = mix(uShallow, uDeep, smoothstep(300.0, 1600.0, d));
    col += swell * 0.012 + shimmer * 0.03;
    col = mix(col, uBackground, smoothstep(1400.0, 3600.0, d));
    gl_FragColor = vec4(col, 1.0);
  }
`;

const POINTS_VERTEX = /* glsl */ `
  attribute float aPhase;
  attribute float aSize;
  attribute vec3 aColor;
  uniform float uTime;
  uniform float uTwinkle;
  uniform float uPixelRatio;
  varying vec3 vColor;
  varying float vAlpha;
  void main() {
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    gl_Position = projectionMatrix * mv;
    vColor = aColor;
    vAlpha = mix(1.0, 0.55 + 0.45 * sin(uTime * 1.6 + aPhase), uTwinkle);
    gl_PointSize = aSize * uPixelRatio * (320.0 / -mv.z);
  }
`;

const POINTS_FRAGMENT = /* glsl */ `
  varying vec3 vColor;
  varying float vAlpha;
  void main() {
    float d = length(gl_PointCoord - 0.5);
    if (d > 0.5) discard;
    float a = smoothstep(0.5, 0.0, d) * vAlpha;
    gl_FragColor = vec4(vColor * a, a);
  }
`;

function pointsMaterial(twinkle) {
  return new THREE.ShaderMaterial({
    uniforms: {
      uTime: { value: 0 },
      uTwinkle: { value: twinkle ? 1 : 0 },
      uPixelRatio: { value: Math.min(window.devicePixelRatio, 2) },
    },
    vertexShader: POINTS_VERTEX,
    fragmentShader: POINTS_FRAGMENT,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
}

// ---------- 3D pieces -------------------------------------------------------

function landMesh(poly, texture) {
  const shape = new THREE.Shape(poly.map((p) => new THREE.Vector2(p.x, -p.z)));
  const geometry = new THREE.ExtrudeGeometry(shape, { depth: LAND_Y, bevelEnabled: false, curveSegments: 1 });
  geometry.rotateX(-Math.PI / 2);
  const top = new THREE.MeshBasicMaterial({ map: texture });
  const side = new THREE.MeshBasicMaterial({ color: PALETTE.side });
  return new THREE.Mesh(geometry, [top, side]);
}

function coastLine(poly, color, opacity) {
  const pts = poly.map((p) => new THREE.Vector3(p.x, LAND_Y + 0.25, p.z));
  return new THREE.LineLoop(
    new THREE.BufferGeometry().setFromPoints(pts),
    new THREE.LineBasicMaterial({ color, transparent: true, opacity })
  );
}

function edgePoint(fromLand, toward, inside) {
  // Walk from a point inside `fromLand` toward `toward` until we leave the coast.
  const dir = new THREE.Vector2(toward.x - inside.x, toward.z - inside.z);
  const len = dir.length();
  dir.normalize();
  let last = { x: inside.x, z: inside.z };
  for (let s = 0; s <= len; s += 2) {
    const p = { x: inside.x + dir.x * s, z: inside.z + dir.y * s };
    if (!pointInPolygon(p.x, p.z, fromLand.poly)) return last;
    last = p;
  }
  return last;
}

function anchorFor(land, other) {
  // The mainland is huge: bridge from the point level with the other island.
  return land.id === "mainland" ? { x: -700, z: other.cz } : { x: land.cx, z: land.cz };
}

// ---------- public API ------------------------------------------------------

/**
 * Build the Gotham map into `scene` for the given districts (from the server).
 * Returns handles for animation, labels and camera targets.
 */
export function buildGotham(scene, districts, { anisotropy = 4 } = {}) {
  const group = new THREE.Group();
  group.name = "gotham-map";
  scene.add(group);

  // Landmasses: the memory districts plus scenery.
  const lands = [];
  const mainland = { id: "mainland", poly: mainlandPolygon(), cx: -800, cz: 0, rx: 300, rz: 1100, seed: 29, angle: 0.0, parks: 6 };
  lands.push(mainland);

  for (const d of districts) {
    const f = DISTRICT_FLAVOUR[d.slug] ?? DEFAULT_FLAVOUR;
    const rx = d.radius * f.sx;
    const rz = d.radius * f.sz;
    lands.push({
      id: d.slug,
      district: d,
      name: d.name,
      sub: f.place,
      cx: d.anchor_x,
      cz: d.anchor_z,
      rx, rz,
      seed: f.seed,
      angle: f.angle,
      parks: 2,
      poly: islandPolygon(d.anchor_x, d.anchor_z, rx, rz, f.angle, f.seed),
    });
  }
  for (const s of SCENERY_ISLANDS) {
    lands.push({ ...s, parks: s.rx > 150 ? 3 : 1, poly: islandPolygon(s.cx, s.cz, s.rx, s.rz, s.angle, s.seed) });
  }
  const byId = new Map(lands.map((l) => [l.id, l]));

  // Highways: one loop per island, plus the mainland expressway.
  const loops = lands
    .filter((l) => l.id !== "mainland" && Math.max(l.rx, l.rz) > 75)
    .map((l) => ({ land: l, poly: scalePolygon(l.poly, l.cx, l.cz, 0.8) }));
  const mainlandRoad = [];
  for (let z = BOUNDS.minZ; z <= BOUNDS.maxZ; z += 25) {
    mainlandRoad.push({ x: -680 + 22 * Math.sin(z * 0.004), z });
  }

  // Paint the 2D map once into a texture shared by every landmass.
  const canvas = document.createElement("canvas");
  canvas.width = TEX_SIZE;
  canvas.height = TEX_SIZE;
  const ctx = canvas.getContext("2d");
  for (const land of lands) drawLandmass(ctx, land);
  drawHighways(ctx, loops.map((l) => l.poly), mainlandRoad);

  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = anisotropy;
  // Extruded caps use shape coordinates (x, -z) as UVs; map them onto the canvas.
  const W = BOUNDS.maxX - BOUNDS.minX;
  const H = BOUNDS.maxZ - BOUNDS.minZ;
  texture.repeat.set(1 / W, 1 / H);
  texture.offset.set(-BOUNDS.minX / W, BOUNDS.maxZ / H);

  for (const land of lands) {
    group.add(landMesh(land.poly, texture));
    if (land.district) {
      group.add(coastLine(land.poly, land.district.color, 0.95));
      group.add(coastLine(scalePolygon(land.poly, land.cx, land.cz, 1.025), land.district.color, 0.25));
    } else if (land.id !== "mainland") {
      group.add(coastLine(land.poly, 0x56606c, 0.6));
    }
  }

  // Ocean and river.
  const oceanMaterial = new THREE.ShaderMaterial({
    uniforms: {
      uTime: { value: 0 },
      uShallow: { value: new THREE.Color("#0d3a44") },
      uDeep: { value: new THREE.Color("#07222a") },
      uBackground: { value: new THREE.Color("#07090c") },
    },
    vertexShader: OCEAN_VERTEX,
    fragmentShader: OCEAN_FRAGMENT,
  });
  const ocean = new THREE.Mesh(new THREE.PlaneGeometry(9000, 9000, 1, 1), oceanMaterial);
  ocean.rotation.x = -Math.PI / 2;
  ocean.position.y = 0;
  group.add(ocean);

  // Bridges.
  const bridgeCurves = [];
  const deckMaterial = new THREE.MeshBasicMaterial({ color: 0x6c7580 });
  const railMaterial = new THREE.LineBasicMaterial({ color: 0xcfd8e3, transparent: true, opacity: 0.55 });
  for (const [aId, bId] of BRIDGES) {
    const a = byId.get(aId);
    const b = byId.get(bId);
    if (!a || !b) continue;
    const aIn = anchorFor(a, b);
    const bIn = anchorFor(b, a);
    const start = edgePoint(a, bIn, aIn);
    const end = edgePoint(b, aIn, bIn);
    const dx = end.x - start.x;
    const dz = end.z - start.z;
    const length = Math.hypot(dx, dz) + 16; // run a little onto each shore
    const deck = new THREE.Mesh(new THREE.BoxGeometry(length, 1.4, 6), deckMaterial);
    deck.position.set((start.x + end.x) / 2, LAND_Y + 0.4, (start.z + end.z) / 2);
    deck.rotation.y = -Math.atan2(dz, dx);
    group.add(deck);
    const p0 = new THREE.Vector3(start.x, LAND_Y + 1.4, start.z);
    const p1 = new THREE.Vector3(end.x, LAND_Y + 1.4, end.z);
    group.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints([p0, p1]), railMaterial));
    bridgeCurves.push(new THREE.LineCurve3(p0, p1));
  }

  // Highway curves for traffic.
  const highwayCurves = loops.map(({ poly }) =>
    new THREE.CatmullRomCurve3(
      poly.filter((_, i) => i % 4 === 0).map((p) => new THREE.Vector3(p.x, LAND_Y + 0.8, p.z)),
      true
    )
  );
  highwayCurves.push(
    new THREE.CatmullRomCurve3(mainlandRoad.map((p) => new THREE.Vector3(p.x, LAND_Y + 0.8, p.z)), false)
  );

  // City lights: warm and cool points scattered over the land, twinkling.
  const lightCount = 2600;
  const lightPos = new Float32Array(lightCount * 3);
  const lightColor = new Float32Array(lightCount * 3);
  const lightPhase = new Float32Array(lightCount);
  const lightSize = new Float32Array(lightCount);
  const warm = new THREE.Color("#ffc37a");
  const cool = new THREE.Color("#9fd8ff");
  const pr = rng(4242);
  const weighted = lands.map((l) => ({ l, w: l.id === "mainland" ? 0.25 : l.rx * l.rz }));
  const totalW = weighted.reduce((s, x) => s + x.w, 0);
  let placed = 0;
  let guard = 0;
  while (placed < lightCount && guard++ < lightCount * 40) {
    let pick = pr() * totalW;
    let land = weighted[0].l;
    for (const { l, w } of weighted) { if ((pick -= w) <= 0) { land = l; break; } }
    const range = land.id === "mainland" ? { x0: BOUNDS.minX, x1: -560, z0: BOUNDS.minZ, z1: BOUNDS.maxZ }
      : { x0: land.cx - land.rx * 1.1, x1: land.cx + land.rx * 1.1, z0: land.cz - land.rz * 1.1, z1: land.cz + land.rz * 1.1 };
    const x = range.x0 + pr() * (range.x1 - range.x0);
    const z = range.z0 + pr() * (range.z1 - range.z0);
    if (!pointInPolygon(x, z, land.poly)) continue;
    lightPos.set([x, LAND_Y + 0.6, z], placed * 3);
    const c = pr() < 0.78 ? warm : cool;
    lightColor.set([c.r, c.g, c.b], placed * 3);
    lightPhase[placed] = pr() * 6.28;
    lightSize[placed] = 1.2 + pr() * 2.2;
    placed++;
  }
  const lightsGeometry = new THREE.BufferGeometry();
  lightsGeometry.setAttribute("position", new THREE.BufferAttribute(lightPos.subarray(0, placed * 3), 3));
  lightsGeometry.setAttribute("aColor", new THREE.BufferAttribute(lightColor.subarray(0, placed * 3), 3));
  lightsGeometry.setAttribute("aPhase", new THREE.BufferAttribute(lightPhase.subarray(0, placed), 1));
  lightsGeometry.setAttribute("aSize", new THREE.BufferAttribute(lightSize.subarray(0, placed), 1));
  const lightsMaterial = pointsMaterial(true);
  group.add(new THREE.Points(lightsGeometry, lightsMaterial));

  // Traffic: headlights one way, tail lights the other, on highways and bridges.
  const cars = [];
  const tr = rng(777);
  const head = new THREE.Color("#fff1d6");
  const tail = new THREE.Color("#ff4d5e");
  // speed is in world units per second.
  const addCars = (curve, count, speed) => {
    const length = Math.max(curve.getLength(), 1);
    for (let i = 0; i < count; i++) {
      const dir = i % 2 === 0 ? 1 : -1;
      cars.push({ curve, length, t: tr(), speed: speed * (0.7 + tr() * 0.6) * dir, color: dir > 0 ? head : tail });
    }
  };
  highwayCurves.forEach((c) => addCars(c, Math.max(6, Math.round(c.getLength() / 70)), 28));
  bridgeCurves.forEach((c) => addCars(c, 4, 22));
  const carPos = new Float32Array(cars.length * 3);
  const carColor = new Float32Array(cars.length * 3);
  const carPhase = new Float32Array(cars.length);
  const carSize = new Float32Array(cars.length).fill(3.2);
  cars.forEach((car, i) => carColor.set([car.color.r, car.color.g, car.color.b], i * 3));
  const carsGeometry = new THREE.BufferGeometry();
  carsGeometry.setAttribute("position", new THREE.BufferAttribute(carPos, 3));
  carsGeometry.setAttribute("aColor", new THREE.BufferAttribute(carColor, 3));
  carsGeometry.setAttribute("aPhase", new THREE.BufferAttribute(carPhase, 1));
  carsGeometry.setAttribute("aSize", new THREE.BufferAttribute(carSize, 1));
  const carsMaterial = pointsMaterial(false);
  const carsPoints = new THREE.Points(carsGeometry, carsMaterial);
  carsPoints.frustumCulled = false;
  group.add(carsPoints);
  const tmp = new THREE.Vector3();

  // The bat-signal: a slow-sweeping beam from a rooftop in the Wayne Tower district.
  const signalLand = byId.get("midtown") ?? lands[1];
  const signal = new THREE.Group();
  signal.position.set(signalLand.cx - signalLand.rx * 0.55, LAND_Y + 70, signalLand.cz + signalLand.rz * 0.2);
  const beam = new THREE.Mesh(
    new THREE.ConeGeometry(24, 420, 32, 1, true),
    new THREE.MeshBasicMaterial({
      color: 0xffe7a3, transparent: true, opacity: 0.035,
      blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide,
    })
  );
  beam.geometry.translate(0, -210, 0); // apex at the lamp, widening upward after the flip
  beam.rotation.x = Math.PI;
  const lamp = new THREE.Mesh(new THREE.SphereGeometry(3, 12, 12), new THREE.MeshBasicMaterial({ color: 0xfff2c4 }));
  const pivot = new THREE.Group();
  pivot.add(beam);
  pivot.rotation.z = -0.55;
  signal.add(pivot, lamp);
  group.add(signal);

  // Labels for the HTML overlay.
  const labels = [];
  for (const land of lands) {
    if (land.id === "mainland") continue;
    labels.push({
      kind: land.district ? "district" : "place",
      text: land.name,
      sub: land.sub || "",
      color: land.district?.color,
      slug: land.district?.slug,
      pos: new THREE.Vector3(land.cx, LAND_Y + (land.district ? 40 : 6), land.cz - land.rz * (land.district ? 0.55 : 0)),
    });
  }
  labels.push({ kind: "place", text: "Bristol", sub: "Wayne Estate", pos: new THREE.Vector3(-820, LAND_Y + 6, -460) });
  labels.push({ kind: "place", text: "Burnside", sub: "", pos: new THREE.Vector3(-800, LAND_Y + 6, 520) });
  for (const w of WATER_LABELS) labels.push({ kind: "water", text: w.text, pos: new THREE.Vector3(w.x, 2, w.z) });

  const districtTargets = new Map(
    lands.filter((l) => l.district).map((l) => [l.id, { center: new THREE.Vector3(l.cx, LAND_Y, l.cz), radius: Math.max(l.rx, l.rz) }])
  );

  return {
    group,
    labels,
    districtTargets,
    update(time, dt) {
      oceanMaterial.uniforms.uTime.value = time;
      lightsMaterial.uniforms.uTime.value = time;
      cars.forEach((car, i) => {
        car.t = (((car.t + (car.speed * dt) / car.length) % 1) + 1) % 1;
        car.curve.getPointAt(car.t, tmp);
        carPos[i * 3] = tmp.x;
        carPos[i * 3 + 1] = tmp.y;
        carPos[i * 3 + 2] = tmp.z;
      });
      carsGeometry.attributes.position.needsUpdate = true;
      pivot.rotation.y = time * 0.15;
      beam.material.opacity = 0.03 + Math.sin(time * 0.7) * 0.008;
    },
    dispose() {
      scene.remove(group);
      group.traverse((o) => {
        o.geometry?.dispose?.();
        const m = o.material;
        (Array.isArray(m) ? m : m ? [m] : []).forEach((mm) => mm.dispose());
      });
      texture.dispose();
    },
  };
}
