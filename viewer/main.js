import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

const NEUTRAL = [0.5, 0.5, 0.5];
const BP_RP_STOPS = [
  [-0.4, [0.61, 0.70, 1.0]],
  [0.3, [0.95, 0.96, 1.0]],
  [0.8, [1.0, 0.93, 0.7]],
  [1.5, [1.0, 0.7, 0.4]],
  [3.0, [1.0, 0.4, 0.25]],
];
const DEFAULTS = { STAR_PX: 6, GLOW: 4, M_GLOW: 8, I_FLOOR: 0.1, M_SAT: 1, M_LIM: 12, TRACK: 0.2 };
const SETTINGS_KEY = "known-volume-settings";
const MISSING_ABS_G = 99; // sentinel: NaN isn't reliable in GLSL
const LY_PER_PC = 3.26156;
const AU_PER_LY = 63241;
const PC_PER_AU = 1 / AU_PER_LY / LY_PER_PC;
const MIN_DISTANCE_PC = 0.05 * PC_PER_AU;
const NEAR_PC = 0.01;
// Wheel zoom of ~1.25x per notch: OrbitControls scales by 0.95^(zoomSpeed * |deltaY| / (100 * floor(dpr))).
// Provisional: assumes deltaY 48 at dpr 2 until measured on Schuyler's mouse.
const ZOOM_SPEED = 18;
const PINCH_ZOOM_SPEED = ZOOM_SPEED / 4; // wheel events with ctrlKey are trackpad pinches; provisional like ZOOM_SPEED
const REBASE_FACTOR = 100; // keeps float32 rounding near the target to ~0.006 px (6e-8 × 100 × targetDist vs ~1e-3 × targetDist per px)
const PLANET_TINT = [0.45, 0.85, 1.0];
const TRACK_SEGMENTS = 64;
const TRACK_MIN_PX = 2; // tracks smaller than this across would draw as stray dots
const SCALE_MAX_PX = 120;
const PICK_PX = 8;
const GLIDE_MS = 600;
const KEY_ZOOM = 0.8; // camera distance factor per Page Up
const VIEW_LY = 1; // camera distance from a double-clicked object with no companions, after the glide
const SYSTEM_FILL = 0.7; // a double-clicked system's tracks span this fraction of the shorter screen dimension
const RING_PX = 10;
const LABEL_OFFSET = 40; // px right and up from the object to the label's corner (matches #label in index.html)
const BOX_RADIUS = 14; // matches --radius in index.html
const ORIGIN = [0, 0, 0];
const ROTATE_STEP = THREE.MathUtils.degToRad(2);
const POLAR_EPS = 1e-6; // OrbitControls keeps the polar angle this far from the poles
const Z_AXIS = new THREE.Vector3(0, 0, 1);
const NO_LIMIT = 1e9; // pc; the view range's "all", finite so it can go in a shader uniform
const MAX_RESULTS = 10;
const GREEK = { α: "alpha", β: "beta", γ: "gamma", δ: "delta", ε: "epsilon", ζ: "zeta", η: "eta", θ: "theta",
  ι: "iota", κ: "kappa", λ: "lambda", μ: "mu", ν: "nu", ξ: "xi", ο: "omicron", π: "pi", ρ: "rho", σ: "sigma",
  τ: "tau", υ: "upsilon", φ: "phi", χ: "chi", ψ: "psi", ω: "omega" };
const GREEK_RE = new RegExp(`[${Object.keys(GREEK).join("")}]`, "g");

const vertex = `
  attribute vec3 color;
  attribute float absG;
  attribute float companionOfCentre;
  uniform float uPx;
  uniform float uRange;
  uniform vec3 uCentre;
  uniform float STAR_PX, GLOW, M_GLOW, I_FLOOR, M_SAT, M_LIM, TRACK;
  varying vec3 vColor;
  varying float vI;
  void main() {
    if (length(position - uCentre) > uRange) { // positions are relative to the render origin
      gl_Position = vec4(0.0, 0.0, 2.0, 1.0); // outside the clip volume, so the point isn't drawn
      return;
    }
    vColor = color;
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    float d = max(length(mv.xyz), 1e-6);
    float m = absG + 5.0 * log2(d / 10.0) * 0.30103;
    vI = absG >= 90.0 ? I_FLOOR
      : m > M_LIM ? 0.0
      : I_FLOOR + (1.0 - I_FLOOR) * clamp((M_LIM - m) / (M_LIM - M_SAT), 0.0, 1.0);
    // Companions of the centre peak at no less than twice the track's grey, so each shows on its track.
    if (companionOfCentre > 0.5) vI = max(vI, 2.0 * TRACK / max(max(color.r, color.g), color.b));
    gl_PointSize = STAR_PX * (1.0 + (GLOW - 1.0) * clamp((M_GLOW - m) / (M_GLOW - M_SAT), 0.0, 1.0)) * uPx;
    gl_Position = projectionMatrix * mv;
  }`;
const fragment = `
  varying vec3 vColor;
  varying float vI;
  void main() {
    float r = length(gl_PointCoord - 0.5);
    gl_FragColor = vec4(vColor * vI * exp(-16.0 * r * r), 1.0);
  }`;
// One instance per companion or planet: a circle around its primary or host, facing Sol.
const trackVertex = `
  attribute vec3 centre;
  attribute vec3 axisU;
  attribute vec3 axisV;
  uniform float uRange;
  uniform vec3 uCentre;
  uniform float uHalfHeight;
  void main() {
    float across = 2.0 * length(axisU) * projectionMatrix[1][1] * uHalfHeight
      / length((modelViewMatrix * vec4(centre, 1.0)).xyz);
    if (length(centre - uCentre) > uRange || across < ${TRACK_MIN_PX.toFixed(1)}) {
      gl_Position = vec4(0.0, 0.0, 2.0, 1.0);
      return;
    }
    gl_Position = projectionMatrix * modelViewMatrix * vec4(centre + position.x * axisU + position.y * axisV, 1.0);
  }`;
const trackFragment = `
  uniform float TRACK;
  uniform vec3 uTint;
  void main() { gl_FragColor = vec4(uTint * TRACK, 1.0); }`;
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(devicePixelRatio);
renderer.setSize(innerWidth, innerHeight);
document.body.appendChild(renderer.domElement);

const camera = new THREE.PerspectiveCamera(50, innerWidth / innerHeight, NEAR_PC, 2000);
camera.up.set(0, 0, 1);
camera.position.set(70, -70, 40);
const controls = new OrbitControls(camera, renderer.domElement);
controls.minDistance = MIN_DISTANCE_PC;
controls.maxDistance = 1000;
controls.zoomSpeed = ZOOM_SPEED;
// Capture phase, so it runs before OrbitControls' wheel listener on the canvas.
addEventListener("wheel", (e) => { controls.zoomSpeed = e.ctrlKey ? PINCH_ZOOM_SPEED : ZOOM_SPEED; }, { capture: true });
// Ctrl/Cmd/Shift+arrows rotate by ROTATE_STEP. OrbitControls' own key rotation is a full turn divided by the
// canvas height in pixels (~0.3°), so this listener must be registered before listenToKeyEvents to pre-empt it.
addEventListener("keydown", (e) => {
  if (!(e.ctrlKey || e.metaKey || e.shiftKey) || !e.code.startsWith("Arrow")) return;
  const arm = new THREE.Vector3().subVectors(camera.position, controls.target);
  if (e.code === "ArrowLeft" || e.code === "ArrowRight") {
    arm.applyAxisAngle(Z_AXIS, e.code === "ArrowLeft" ? -ROTATE_STEP : ROTATE_STEP);
  } else {
    const polar = Math.acos(arm.z / arm.length());
    const next = THREE.MathUtils.clamp(polar + (e.code === "ArrowUp" ? -ROTATE_STEP : ROTATE_STEP),
      POLAR_EPS, Math.PI - POLAR_EPS);
    arm.applyAxisAngle(new THREE.Vector3().crossVectors(Z_AXIS, arm).normalize(), next - polar);
  }
  camera.position.copy(controls.target).add(arm);
  controls.update();
  e.preventDefault();
  e.stopImmediatePropagation();
});
controls.listenToKeyEvents(window); // arrows pan
addEventListener("keydown", (e) => {
  if ((e.key !== "PageUp" && e.key !== "PageDown") || e.ctrlKey || e.metaKey) return;
  e.preventDefault();
  const zoom = new THREE.Vector3().subVectors(camera.position, controls.target)
    .multiplyScalar(e.key === "PageUp" ? KEY_ZOOM : 1 / KEY_ZOOM);
  camera.position.copy(controls.target).add(zoom);
  controls.update(); // also clamps to min/maxDistance
});

const scene = new THREE.Scene();

function bpRpColor(v) {
  if (Number.isNaN(v)) return NEUTRAL;
  const s = BP_RP_STOPS;
  if (v <= s[0][0]) return s[0][1];
  for (let i = 1; i < s.length; i++) {
    if (v <= s[i][0]) {
      const t = (v - s[i - 1][0]) / (s[i][0] - s[i - 1][0]);
      return s[i - 1][1].map((c, k) => c + t * (s[i][1][k] - c));
    }
  }
  return s[s.length - 1][1];
}

const settings = { ...DEFAULTS, ...JSON.parse(localStorage.getItem(SETTINGS_KEY)) };

const [buf, meta, metaBuf] = await Promise.all([
  fetch("data/points.bin").then((r) => r.arrayBuffer()),
  fetch("data/meta.json").then((r) => r.json()),
  fetch("data/meta.bin").then((r) => r.arrayBuffer()),
]);
const N = meta.count;
const pos = new Float32Array(buf, 0, 3 * N);
const bpRp = new Float32Array(buf, 12 * N, N);
const absG = new Float32Array(buf, 16 * N, N).map((g) => (Number.isNaN(g) ? MISSING_ABS_G : g));
const typeCode = new Uint8Array(buf, 20 * N, N);
const primary = new Int32Array(metaBuf, 0, N);
const sptCode = new Uint16Array(metaBuf, 4 * N, N);
const tagCode = new Uint8Array(metaBuf, 6 * N, N);

// pos holds absolute positions for all JS logic. The GPU gets positions relative to a render origin (rel, with
// the Points object moved to the origin), which rebase() keeps near the orbit target, so float32 rounding
// grows with distance from the target, not Sol.
const origin = new THREE.Vector3();
const uCentre = { value: new THREE.Vector3() }; // the centre object's position relative to the origin
const rel = new Float32Array(3 * N);
const colors = new Float32Array(3 * N);
const geometry = new THREE.BufferGeometry();
geometry.setAttribute("position", new THREE.BufferAttribute(rel, 3));
geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
geometry.setAttribute("absG", new THREE.BufferAttribute(absG, 1));
const companionOfCentre = new Float32Array(N);
geometry.setAttribute("companionOfCentre", new THREE.BufferAttribute(companionOfCentre, 1));
const material = new THREE.ShaderMaterial({
  vertexShader: vertex,
  fragmentShader: fragment,
  uniforms: { uPx: { value: devicePixelRatio }, uRange: { value: NO_LIMIT }, uCentre,
    ...Object.fromEntries(Object.keys(settings).map((k) => [k, { value: settings[k] }])) },
  blending: THREE.AdditiveBlending,
  transparent: true,
  depthWrite: false,
});
const points = new THREE.Points(geometry, material);
scene.add(points);

const companions = [];
primary.forEach((p, c) => { if (p >= 0) companions.push([c, p]); });
const primaryOf = new Int32Array(N).fill(-1);
const companionsOf = new Map();
for (const [c, p] of companions) {
  primaryOf[c] = p;
  companionsOf.set(p, [...(companionsOf.get(p) ?? []), c]);
}
const unitCircle = new Float32Array(3 * TRACK_SEGMENTS);
for (let k = 0; k < TRACK_SEGMENTS; k++) {
  unitCircle[3 * k] = Math.cos(2 * Math.PI * k / TRACK_SEGMENTS);
  unitCircle[3 * k + 1] = Math.sin(2 * Math.PI * k / TRACK_SEGMENTS);
}
const uHalfHeight = { value: innerHeight / 2 };
function makeTracks(n, tint) {
  const geometry = new THREE.InstancedBufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(unitCircle, 3));
  for (const name of ["centre", "axisU", "axisV"]) {
    geometry.setAttribute(name, new THREE.InstancedBufferAttribute(new Float32Array(3 * n), 3));
  }
  const lines = new THREE.LineLoop(geometry, new THREE.ShaderMaterial({
    vertexShader: trackVertex,
    fragmentShader: trackFragment,
    uniforms: { uRange: material.uniforms.uRange, uCentre, TRACK: material.uniforms.TRACK, uHalfHeight,
      uTint: { value: new THREE.Vector3(...tint) } },
    depthWrite: false,
  }));
  lines.frustumCulled = false; // three culls by the base circle's bounding sphere, which ignores the instances
  scene.add(lines);
  return lines;
}
const tracks = makeTracks(companions.length, [1, 1, 1]);
const toCompanion = new THREE.Vector3();
const primaryDir = new THREE.Vector3();
companions.forEach(([c, p], k) => {
  primaryDir.fromArray(pos, 3 * p);
  toCompanion.fromArray(pos, 3 * c).sub(primaryDir).toArray(tracks.geometry.attributes.axisU.array, 3 * k);
  primaryDir.normalize().cross(toCompanion).toArray(tracks.geometry.attributes.axisV.array, 3 * k);
});

const planets = Object.entries(meta.orbits).flatMap(([h, as]) => as.map((a) => [Number(h), a * PC_PER_AU]));
const planetTracks = makeTracks(planets.length, PLANET_TINT);
const hostDir = new THREE.Vector3();
const planetU = new THREE.Vector3();
const planetV = new THREE.Vector3();
planets.forEach(([h, a], k) => {
  hostDir.fromArray(pos, 3 * h).normalize();
  planetU.crossVectors(hostDir, Z_AXIS).normalize();
  planetV.crossVectors(hostDir, planetU).multiplyScalar(a).toArray(planetTracks.geometry.attributes.axisV.array, 3 * k);
  planetU.multiplyScalar(a).toArray(planetTracks.geometry.attributes.axisU.array, 3 * k);
});

for (let i = 0; i < N; i++) colors.set(bpRpColor(bpRp[i]), 3 * i);

const raycaster = new THREE.Raycaster();

// Apparent magnitude from the camera, as the shader computes it; Infinity when there's no magnitude.
function apparentMag(i) {
  if (absG[i] >= 90) return Infinity;
  const d = Math.max(Math.hypot(pos[3 * i] - camera.position.x, pos[3 * i + 1] - camera.position.y,
    pos[3 * i + 2] - camera.position.z), 1e-6);
  return absG[i] + 5 * Math.log2(d / 10) * 0.30103;
}
const drawn = (i) => absG[i] >= 90 || apparentMag(i) <= settings.M_LIM || primaryOf[i] === centre;
const separation = (a, b) => Math.hypot(pos[3 * a] - pos[3 * b], pos[3 * a + 1] - pos[3 * b + 1],
  pos[3 * a + 2] - pos[3 * b + 2]);

const sol = meta.name.indexOf("Sol");
let centre = sol;
let selected = -1;
let range = NO_LIMIT;

const trackHosts = [[tracks, companions.map(([, p]) => p)], [planetTracks, planets.map(([h]) => h)]];
function rebase(o) {
  origin.copy(o); // a copy: aliasing controls.target would make the rebase check always 0
  for (let k = 0; k < 3 * N; k++) rel[k] = pos[k] - origin.getComponent(k % 3);
  for (const [lines, hosts] of trackHosts) {
    const attr = lines.geometry.attributes.centre;
    hosts.forEach((h, k) => {
      for (let j = 0; j < 3; j++) attr.array[3 * k + j] = pos[3 * h + j] - origin.getComponent(j);
    });
    attr.needsUpdate = true;
    lines.position.copy(origin);
  }
  geometry.attributes.position.needsUpdate = true;
  geometry.computeBoundingSphere(); // three caches it; raycasting and culling use it
  points.position.copy(origin);
  uCentre.value.fromArray(pos, 3 * centre).sub(origin);
}
rebase(controls.target);

const inRange = (i) => separation(i, centre) <= range;
const visible = (i) => inRange(i) && drawn(i);

const centreBox = document.getElementById("centre");
const label = document.getElementById("label");
const mark = document.getElementById("mark");
const crosshair = document.getElementById("crosshair");
const solRing = document.getElementById("sol-ring");
const ring = document.getElementById("ring");
const line = document.getElementById("line");
ring.setAttribute("r", RING_PX);
// The ring, line and label move as one element (#mark), so they can't drift apart while panning.
// The line runs at 45° from the ring's edge to the label's rounded bottom-left corner.
const ringEdge = RING_PX * Math.SQRT1_2;
const cornerArc = LABEL_OFFSET + BOX_RADIUS * (1 - Math.SQRT1_2);
line.setAttribute("x1", ringEdge);
line.setAttribute("y1", -ringEdge);
line.setAttribute("x2", cornerArc);
line.setAttribute("y2", -cornerArc);

const samePos = (a, b) => pos[3 * a] === pos[3 * b] && pos[3 * a + 1] === pos[3 * b + 1] && pos[3 * a + 2] === pos[3 * b + 2];
const coincident = (i) => Array.from({ length: N }, (_, j) => j).filter((j) => samePos(i, j));

// DR3 source ids for objects named "Gaia DR3 <id>"; fetched the first time one is shown or searched for.
let gaia = null;
let gaiaLoad = null;
function loadGaia() {
  gaiaLoad ??= fetch("data/gaia.bin").then((r) => r.arrayBuffer()).then((b) => {
    gaia = new BigUint64Array(b);
    buildIndex();
    fillBox(centreBox, centre, ORIGIN, "from Sol");
    if (selected >= 0) fillLabel();
    runSearch();
  });
}
function nameOf(i) {
  if (meta.name[i] !== null) return meta.name[i];
  if (gaia) return `Gaia DR3 ${gaia[i]}`;
  loadGaia();
  return "Gaia DR3 …";
}

function distText(pc) {
  const ly = pc * LY_PER_PC;
  if (ly < 0.1) return `${Math.round(ly * AU_PER_LY)} AU`;
  return ly < 10 ? `${ly.toFixed(1)} ly` : `${Math.round(ly)} ly`;
}

function textDiv(className, text) {
  const el = document.createElement("div");
  el.className = className;
  el.textContent = text;
  return el;
}

function fillBox(box, i, ref, suffix) {
  box.replaceChildren(...coincident(i).map((j) => {
    const d = Math.hypot(pos[3 * j] - ref[0], pos[3 * j + 1] - ref[1], pos[3 * j + 2] - ref[2]);
    const type = meta.types[typeCode[j]];
    const spt = meta.spt_table[sptCode[j]];
    const second = [meta.tag_table[tagCode[j]], type === "star" || spt ? "" : type.replaceAll("_", " "), spt,
      absG[j] < MISSING_ABS_G ? `Mag ${absG[j].toFixed(1).replace(/^-0\.0$/, "0.0")}` : "", d > 0 ? `${distText(d)} ${suffix}` : ""]
      .filter(Boolean).join(" \u00b7 ");
    const entry = document.createElement("div");
    entry.className = "entry";
    entry.append(textDiv("name", nameOf(j)));
    if (second) entry.append(textDiv("", second));
    if (meta.planets[j]) entry.append(textDiv("", `planets: ${meta.planets[j].join(", ")}`));
    return entry;
  }));
}

const fillLabel = () => fillBox(label, selected, pos.subarray(3 * centre, 3 * centre + 3), "away");
fillBox(centreBox, centre, ORIGIN, "from Sol");

const projected = new THREE.Vector3();
// Screen position of object i as a CSS translate, or null when it's behind the camera.
function screenTranslate(i) {
  projected.fromArray(pos, 3 * i).project(camera);
  if (projected.z > 1) return null;
  return `translate(${(projected.x + 1) / 2 * innerWidth}px, ${(1 - projected.y) / 2 * innerHeight}px)`;
}

function placeOverlays() {
  const at = selected >= 0 && visible(selected) ? screenTranslate(selected) : null;
  mark.hidden = !at;
  if (at) mark.style.transform = at;
  const c = visible(centre) ? screenTranslate(centre) : null;
  crosshair.style.display = c ? "" : "none";
  if (c) crosshair.style.transform = c;
  // Not gated on visible(): the ring has to find Sol even where it's too faint to draw.
  const s = centre !== sol ? screenTranslate(sol) : null;
  solRing.style.display = s ? "" : "none";
  if (s) solRing.style.transform = s;
}

function pick(event) {
  const rect = renderer.domElement.getBoundingClientRect();
  const ndc = new THREE.Vector2(
    ((event.clientX - rect.left) / rect.width) * 2 - 1,
    -((event.clientY - rect.top) / rect.height) * 2 + 1);
  raycaster.setFromCamera(ndc, camera);
  const px = Math.max(PICK_PX, settings.STAR_PX * settings.GLOW / 2);
  const tolerance = px * THREE.MathUtils.degToRad(camera.fov) / rect.height;
  // World radius wide enough for the farthest point in the volume; the angular filter does the real work.
  raycaster.params.Points.threshold = tolerance * (camera.position.length() + 100);
  const score = (h) => h.distanceToRay / h.distance;
  const hits = raycaster.intersectObject(points)
    .filter((h) => h.distance > 0 && score(h) <= tolerance && visible(h.index));
  if (!hits.length) return -1;
  const rank = (h) => [apparentMag(h.index), score(h)];
  return hits.reduce((a, b) => {
    const [ma, sa] = rank(a), [mb, sb] = rank(b);
    return mb < ma || (mb === ma && sb < sa) ? b : a;
  }).index;
}

let down = null;
renderer.domElement.addEventListener("pointerdown", (e) => { down = [e.clientX, e.clientY]; });
renderer.domElement.addEventListener("pointerup", (e) => {
  if (down && e.button === 0 && Math.hypot(e.clientX - down[0], e.clientY - down[1]) < 4) {
    const best = pick(e);
    selected = best;
    if (best >= 0) fillLabel();
  }
  down = null;
});
let glide = null;
const ease = (t) => t * t * (3 - 2 * t);
const step = new THREE.Vector3();
const offset = new THREE.Vector3();
// Camera distance that frames i's system (its tracks around the primary) or its planets' orbits, whichever is
// larger, with margin; VIEW_LY for an object with neither.
function viewDistance(i) {
  const p = primaryOf[i] >= 0 ? primaryOf[i] : i;
  const members = companionsOf.get(p);
  const systemRadius = members ? separation(i, p) + Math.max(...members.map((c) => separation(c, p))) : 0;
  const radius = Math.max(systemRadius, ...(meta.orbits[i] ?? []).map((a) => a * PC_PER_AU));
  if (!radius) return VIEW_LY / LY_PER_PC;
  const tanHalfFov = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * Math.min(1, camera.aspect);
  return Math.max(MIN_DISTANCE_PC, radius / (SYSTEM_FILL * tanHalfFov));
}
function goTo(i) {
  centre = i;
  selected = -1;
  uCentre.value.fromArray(pos, 3 * i).sub(origin);
  companionOfCentre.fill(0);
  for (const k of companionsOf.get(i) ?? []) companionOfCentre[k] = 1;
  geometry.attributes.companionOfCentre.needsUpdate = true;
  glide = {
    delta: new THREE.Vector3().fromArray(pos, 3 * i).sub(controls.target),
    r0: camera.position.distanceTo(controls.target),
    r1: viewDistance(i),
    t0: null, // starting the clock in goTo would move the camera before the first glide frame renders
    e: 0,
  };
  fillBox(centreBox, centre, ORIGIN, "from Sol");
  clearSearch();
}
renderer.domElement.addEventListener("dblclick", (e) => {
  const best = pick(e);
  if (best >= 0) goTo(best);
});

const norm = (s) => s.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase()
  .replace(GREEK_RE, (c) => GREEK[c]).replace(/\s+/g, " ").trim()
  .replace(/\u2212/g, "-").replace(/(?<![^ ])j(?=\d|$)/g, "");
// Brightness as seen from Sol orders the results; Sol's distance of 0 puts it first.
const solMag = Array.from({ length: N }, (_, i) =>
  absG[i] + 5 * Math.log10(Math.hypot(pos[3 * i], pos[3 * i + 1], pos[3 * i + 2]) / 10));
// obj is what a result stands for: an object appears once, but a host and its planets are separate results.
// Entries keep a host's row rather than its name, so building the index never needs the Gaia IDs.
let index;
function buildIndex() {
  index = [];
  for (let i = 0; i < N; i++) {
    const name = meta.name[i] ?? (gaia && `Gaia DR3 ${gaia[i]}`);
    if (name) index.push({ key: norm(name), label: name, i, obj: i });
  }
  for (const [row, names] of Object.entries(meta.alt)) {
    for (const a of names) index.push({ key: norm(a), label: a, host: Number(row), i: Number(row), obj: Number(row) });
  }
  let obj = N;
  for (const [host, names] of Object.entries(meta.planets)) {
    for (const p of names) index.push({ key: norm(p), label: p, host: Number(host), i: Number(host), obj: obj++ });
  }
  index.sort((a, b) => solMag[a.i] - solMag[b.i]);
}
buildIndex();

function search(q) {
  const buckets = [[], [], []]; // exact, prefix, substring
  const seen = [new Set(), new Set(), new Set()];
  for (const entry of index) {
    const at = entry.key.indexOf(q);
    if (at < 0) continue;
    const b = entry.key === q ? 0 : at === 0 ? 1 : 2;
    if (seen[b].size < MAX_RESULTS && !seen[b].has(entry.obj)) {
      seen[b].add(entry.obj);
      buckets[b].push(entry);
    }
  }
  const done = new Set();
  return buckets.flat().filter((e) => !done.has(e.obj) && done.add(e.obj)).slice(0, MAX_RESULTS);
}

const searchBox = document.getElementById("search");
const results = document.getElementById("results");
let matches = [];
let highlight = 0;
function showResults() {
  results.replaceChildren(...matches.map((entry, k) => {
    const row = document.createElement("li");
    row.textContent = entry.host === undefined ? entry.label : `${entry.label} (${nameOf(entry.host)})`;
    row.classList.toggle("on", k === highlight);
    row.addEventListener("click", () => choose(entry.i));
    return row;
  }));
  results.hidden = !matches.length;
}
function clearSearch() {
  searchBox.value = "";
  matches = [];
  showResults();
}
function choose(i) {
  goTo(i);
  searchBox.blur();
}
function runSearch() {
  const q = norm(searchBox.value);
  matches = q.length >= 2 ? search(q) : [];
  highlight = 0;
  showResults();
}
searchBox.addEventListener("input", () => {
  if (/gaia|dr3|\d{4}/.test(norm(searchBox.value))) loadGaia();
  runSearch();
});
searchBox.addEventListener("keydown", (e) => {
  e.stopPropagation(); // typing mustn't reach the camera's key handlers on window
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    highlight = Math.max(0, Math.min(matches.length - 1, highlight + (e.key === "ArrowDown" ? 1 : -1)));
    showResults();
  } else if (e.key === "Enter" && matches.length) {
    choose(matches[highlight].i);
  } else if (e.key === "Escape") {
    clearSearch();
  }
});

const rangeSlider = document.getElementById("range");
function applyRange() {
  const v = Number(rangeSlider.value);
  range = v >= Number(rangeSlider.max) ? NO_LIMIT : 10 ** v / LY_PER_PC;
  rangeSlider.nextElementSibling.textContent = range === NO_LIMIT ? "all" : distText(range);
  material.uniforms.uRange.value = range;
}
applyRange();
rangeSlider.addEventListener("input", applyRange);

document.querySelectorAll("input[type=range]").forEach((el) =>
  el.addEventListener("keydown", (e) => e.stopPropagation())); // slider keys mustn't reach the camera's handlers on window
const sliders = document.querySelectorAll("#menu input[type=range]");
function applySlider(el) {
  const k = el.dataset.key;
  settings[k] = Number(el.value);
  el.nextElementSibling.textContent = el.value;
  material.uniforms[k].value = settings[k];
}
function setSliders() {
  sliders.forEach((el) => { el.value = settings[el.dataset.key]; applySlider(el); });
}
const saveSettings = () => localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
setSliders();
sliders.forEach((el) => el.addEventListener("input", () => { applySlider(el); saveSettings(); }));
document.getElementById("reset").addEventListener("click", () => {
  Object.assign(settings, DEFAULTS);
  setSliders();
  saveSettings();
});
const menu = document.getElementById("menu");
document.getElementById("menu-button").addEventListener("click", () => {
  menu.style.display = menu.style.display === "block" ? "none" : "block";
});

addEventListener("resize", () => {
  camera.aspect = innerWidth / innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(innerWidth, innerHeight);
  uHalfHeight.value = innerHeight / 2;
});

const scaleBar = document.getElementById("scale-bar");
const scaleLabel = document.getElementById("scale-label");
// Largest of 1, 2 or 5 times a power of ten that's no bigger than x.
function roundDown(x) {
  const p = 10 ** Math.floor(Math.log10(x));
  return [5 * p, 2 * p, p].find((v) => v <= x);
}
// The bar measures lengths at the orbit target's distance; units follow distText (AU under 0.1 ly).
function placeScale(targetDist) {
  const pxPerPc = innerHeight / (2 * targetDist * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)));
  const maxLy = SCALE_MAX_PX / pxPerPc * LY_PER_PC;
  const [len, unit, perLy] = maxLy < 0.1 ? [roundDown(maxLy * AU_PER_LY), "AU", AU_PER_LY] : [roundDown(maxLy), "ly", 1];
  scaleBar.style.width = `${len / perLy / LY_PER_PC * pxPerPc}px`;
  scaleLabel.textContent = `${+len.toPrecision(1)} ${unit}`;
}

renderer.setAnimationLoop(() => {
  if (glide) {
    glide.t0 ??= performance.now();
    const t = Math.min((performance.now() - glide.t0) / GLIDE_MS, 1);
    const e = ease(t);
    step.copy(glide.delta).multiplyScalar(e - glide.e);
    offset.subVectors(camera.position, controls.target);
    controls.target.add(step);
    const r = glide.r0 + (glide.r1 - glide.r0) * e;
    camera.position.copy(controls.target).add(offset.setLength(r));
    controls.update();
    glide.e = e;
    if (t === 1) glide = null;
  }
  const targetDist = camera.position.distanceTo(controls.target);
  if (origin.distanceTo(controls.target) > REBASE_FACTOR * targetDist) rebase(controls.target);
  // A fixed near plane would clip the target once the camera is closer than it (minimum distance is 0.05 AU).
  camera.near = Math.min(NEAR_PC, targetDist / 100);
  camera.updateProjectionMatrix();
  renderer.render(scene, camera);
  placeOverlays();
  placeScale(targetDist);
});
