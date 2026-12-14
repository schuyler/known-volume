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
// Published, the page is at /known-volume/ and the data is a sibling Pages site; served locally, it's data/.
const DATA = location.pathname.startsWith("/known-volume/") ? "/known-volume-data/" : "data/";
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
const HL_TINT = { bd: [1.0, 0.3, 0.9], wd: [0.4, 1.0, 0.4], host: PLANET_TINT };
const vec3 = (t) => `vec3(${t.map((c) => c.toFixed(2)).join(", ")})`;
const TRACK_SEGMENTS = 256;
const TRACK_MIN_PX = 2; // tracks smaller than this across would draw as stray dots
const SCALE_MAX_PX = 120;
const PICK_PX = 8;
const GLIDE_MS = 600;
const KEY_ZOOM = 0.8; // camera distance factor per Page Up
const VIEW_LY = 1; // camera distance from a double-clicked object with no companions, after the glide
const SYSTEM_FILL = 0.7; // a double-clicked system's tracks span this fraction of the shorter screen dimension
const RING_PX = 10;
const HL_MIN_PX = 10; // a highlighted object's point is at least this big, so its ring shows at any distance
const LABEL_OFFSET = 40; // px right and up from the object to the label's corner (matches #label in index.html)
const BOX_RADIUS = 14; // matches --radius in index.html
const ORIGIN = new THREE.Vector3();
const MAX_INFLIGHT = 6; // a browser's per-host HTTP/1.1 connection limit
const ROTATE_SPEED = THREE.MathUtils.degToRad(60); // per second, while an arrow is held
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
  attribute float exempt;
  attribute float kind; // type code: 0 star, 1 brown dwarf, 2 white dwarf
  attribute float host;
  uniform float uHlBd, uHlWd, uHlHost;
  uniform float uPx;
  uniform float uRange;
  uniform vec3 uCentre;
  uniform float STAR_PX, GLOW, M_GLOW, I_FLOOR, M_SAT, M_LIM, TRACK;
  varying vec3 vColor;
  varying vec3 vTint;
  varying float vI;
  varying float vHl;
  void main() {
    if (length(position - uCentre) > uRange) { // positions are relative to the render origin
      gl_Position = vec4(0.0, 0.0, 2.0, 1.0); // outside the clip volume, so the point isn't drawn
      return;
    }
    bool bd = kind > 0.5 && kind < 1.5 && uHlBd > 0.5;
    bool wd = kind > 1.5 && uHlWd > 0.5;
    bool hostOn = host > 0.5 && uHlHost > 0.5;
    bool hl = bd || wd || hostOn;
    vColor = color;
    vTint = hostOn ? ${vec3(HL_TINT.host)} : bd ? ${vec3(HL_TINT.bd)} : ${vec3(HL_TINT.wd)};
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    float d = max(length(mv.xyz), 1e-6);
    float m = absG + 5.0 * log2(d / 10.0) * 0.30103;
    vI = absG >= 90.0 || m > M_LIM ? (hl ? I_FLOOR : 0.0)
      : I_FLOOR + (1.0 - I_FLOOR) * clamp((M_LIM - m) / (M_LIM - M_SAT), 0.0, 1.0);
    // The centre and its companions peak at no less than twice the track's grey, so each shows on its track.
    if (exempt > 0.5) vI = max(vI, 2.0 * TRACK / max(max(vColor.r, vColor.g), vColor.b));
    vHl = hl ? 1.0 : 0.0;
    float px = STAR_PX * (1.0 + (GLOW - 1.0) * clamp((M_GLOW - m) / (M_GLOW - M_SAT), 0.0, 1.0));
    gl_PointSize = (hl ? max(px, ${HL_MIN_PX.toFixed(1)}) : px) * uPx;
    gl_Position = projectionMatrix * mv;
  }`;
const fragment = `
  varying vec3 vColor;
  varying vec3 vTint;
  varying float vI;
  varying float vHl;
  void main() {
    float r = length(gl_PointCoord - 0.5);
    float ring = vHl * smoothstep(0.30, 0.38, r) * (1.0 - smoothstep(0.42, 0.50, r));
    gl_FragColor = vec4(vColor * vI * exp(-16.0 * r * r) + vTint * ring, 1.0);
  }`;
// One instance per companion of the centre's system or per planet: a circle around its primary or host, facing Sol.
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
// Held arrows rotate the camera about the target in the render loop. macOS sends no keyup for a key released
// while Cmd is down, so any Cmd keydown clears the set.
const held = new Set();
addEventListener("keydown", (e) => {
  if (!e.code.startsWith("Arrow")) {
    if (e.metaKey) held.clear();
    return;
  }
  e.preventDefault();
  if (e.metaKey) held.clear();
  else held.add(e.code);
});
addEventListener("keyup", (e) => held.delete(e.code));
addEventListener("blur", () => held.clear());
const arm = new THREE.Vector3();
function rotateHeld(dt) {
  const turn = ROTATE_SPEED * dt;
  const dx = held.has("ArrowRight") - held.has("ArrowLeft");
  const dy = held.has("ArrowDown") - held.has("ArrowUp");
  if (!dx && !dy) return;
  arm.subVectors(camera.position, controls.target);
  arm.applyAxisAngle(Z_AXIS, dx * turn);
  const polar = Math.acos(arm.z / arm.length());
  const next = THREE.MathUtils.clamp(polar + dy * turn, POLAR_EPS, Math.PI - POLAR_EPS);
  arm.applyAxisAngle(new THREE.Vector3().crossVectors(Z_AXIS, arm).normalize(), next - polar);
  camera.position.copy(controls.target).add(arm);
  controls.update();
}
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

const FORMAT_VERSION = 1; // matches scripts/export_viewer.py
const manifest = await fetch(DATA + "bands/manifest.json", { cache: "no-cache" }).then((r) => r.json());
if (manifest.format !== FORMAT_VERSION) {
  document.getElementById("stale").hidden = false;
  throw new Error("data format mismatch");
}
// Every later data fetch carries the export's id, so a new export never gets an old cached file. A file that failed
// less than 1 s ago fails at once without a request.
const failedAt = new Map();
function fetchData(path, kind) {
  if (performance.now() - (failedAt.get(path) ?? -Infinity) < 1000) return Promise.reject(new Error(path));
  return fetch(`${DATA}${path}?v=${manifest.export}`)
    .then((r) => (r.ok ? r[kind]() : Promise.reject(new Error(`${path}: ${r.status}`))))
    .catch((e) => {
      failedAt.set(path, performance.now());
      throw e;
    });
}
const [meta, layerBuf] = await Promise.all([fetchData("meta.json", "json"), fetchData("bands/layer.bin", "arrayBuffer")]);
const N = meta.count;
camera.far = meta.extent + meta.radius;
// The target may stray this far past the volume: a turn toward a shell star keeps its target 1 pc beyond the sphere.
controls.maxTargetRadius = meta.radius + 1.001;

// Per object, filled as its file loads (slot is -1 until then).
const slot = new Int32Array(N).fill(-1); // index into files
const slotIndex = new Int32Array(N); // index within that file
const absG = new Float32Array(N).fill(MISSING_ABS_G);
const typeCode = new Uint8Array(N);
// Filled as label shards arrive (see addShard).
const primaryOf = new Int32Array(N).fill(-1);
const companionsOf = new Map();

// Files hold positions relative to their centre. The GPU gets positions relative to a render origin
// (with each Points moved to the origin), which rebase() keeps near the orbit target, so float32 rounding
// grows with distance from the target, not Sol.
const files = [];
const hlUniform = { bd: { value: 0 }, wd: { value: 0 }, host: { value: 0 } };
const origin = new THREE.Vector3();
const uCentre = { value: new THREE.Vector3() }; // the centre object's position relative to the origin
const material = new THREE.ShaderMaterial({
  vertexShader: vertex,
  fragmentShader: fragment,
  uniforms: { uPx: { value: devicePixelRatio }, uRange: { value: NO_LIMIT }, uCentre,
    uHlBd: hlUniform.bd, uHlWd: hlUniform.wd, uHlHost: hlUniform.host,
    ...Object.fromEntries(Object.keys(settings).map((k) => [k, { value: settings[k] }])) },
  blending: THREE.AdditiveBlending,
  transparent: true,
  depthWrite: false,
});

// Absolute position of a loaded object, or null.
function posOf(id, out) {
  const s = slot[id];
  if (s < 0) return null;
  const { local, centre } = files[s];
  const j = 3 * slotIndex[id];
  return out.set(centre[0] + local[j], centre[1] + local[j + 1], centre[2] + local[j + 2]);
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
let systemTracks = makeTracks(0, [1, 1, 1]); // the companion circles of the centre's system
const planets = Object.entries(meta.orbits).flatMap(([h, as]) => as.map((a) => [Number(h), a * PC_PER_AU]));
const planetTracks = makeTracks(planets.length, PLANET_TINT);
const toCompanion = new THREE.Vector3();
const primaryDir = new THREE.Vector3();
const hostDir = new THREE.Vector3();
const planetU = new THREE.Vector3();
const planetV = new THREE.Vector3();
const scratch = new THREE.Vector3();
// Fills the planet tracks of file fi's hosts; the rest keep zero axes, which the track shader hides.
function fillPlanetTracks(fi) {
  const attrs = planetTracks.geometry.attributes;
  planets.forEach(([h, a], k) => {
    if (slot[h] !== fi) return;
    posOf(h, hostDir);
    scratch.copy(hostDir).sub(origin).toArray(attrs.centre.array, 3 * k);
    hostDir.normalize();
    planetU.crossVectors(hostDir, Z_AXIS).normalize();
    planetV.crossVectors(hostDir, planetU).multiplyScalar(a).toArray(attrs.axisV.array, 3 * k);
    planetU.multiplyScalar(a).toArray(attrs.axisU.array, 3 * k);
  });
  for (const a of [attrs.axisU, attrs.axisV, attrs.centre]) a.needsUpdate = true;
}

const raycaster = new THREE.Raycaster();

// Apparent magnitude from the camera, as the shader computes it; Infinity when there's no magnitude.
function apparentMag(i) {
  if (absG[i] >= 90) return Infinity;
  const d = Math.max(posOf(i, scratch).distanceTo(camera.position), 1e-6);
  return absG[i] + 5 * Math.log2(d / 10) * 0.30103;
}
const highlighted = (i) => (typeCode[i] === 1 && hlUniform.bd.value) || (typeCode[i] === 2 && hlUniform.wd.value)
  || (meta.planets[i] && hlUniform.host.value);
const drawn = (i) => slot[i] >= 0 && (i === centre || primaryOf[i] === centre || highlighted(i) || apparentMag(i) <= settings.M_LIM);
const posA = new THREE.Vector3();
const posB = new THREE.Vector3();
const separation = (a, b) => posOf(a, posA).distanceTo(posOf(b, posB));

const sol = meta.sol;
let centre = sol;
const centrePos = new THREE.Vector3(); // absolute; Sol is at the origin
let selected = -1;
let pending = -1; // a chosen object whose file or label shard is still loading
let range = NO_LIMIT;

const trackHosts = [[systemTracks, []], [planetTracks, planets.map(([h]) => h)]];
function placeFile({ points, ids, local, centre: c }) {
  const position = points.geometry.attributes.position;
  for (let k = 0; k < 3 * ids.length; k++) position.array[k] = c[k % 3] + local[k] - origin.getComponent(k % 3);
  position.needsUpdate = true;
  points.geometry.computeBoundingSphere(); // three caches it; raycasting and culling use it
  points.position.copy(origin);
}
function rebase(o) {
  origin.copy(o); // a copy: aliasing controls.target would make the rebase check always 0
  files.forEach(placeFile);
  for (const [lines, hosts] of trackHosts) {
    const attr = lines.geometry.attributes.centre;
    hosts.forEach((h, k) => {
      if (posOf(h, scratch)) scratch.sub(origin).toArray(attr.array, 3 * k);
    });
    attr.needsUpdate = true;
    lines.position.copy(origin);
  }
  uCentre.value.copy(centrePos).sub(origin);
}
rebase(controls.target);

const inRange = (i) => posOf(i, posA).distanceTo(centrePos) <= range;
const visible = (i) => drawn(i) && inRange(i);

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

// Objects at i's position, by id; they share i's file.
function coincident(i) {
  const p = posOf(i, posA);
  if (!p) return [];
  const same = [];
  const { ids, local, centre: c } = files[slot[i]];
  for (let j = 0; j < ids.length; j++) {
    if (c[0] + local[3 * j] === p.x && c[1] + local[3 * j + 1] === p.y && c[2] + local[3 * j + 2] === p.z) same.push(ids[j]);
  }
  return same.sort((a, b) => a - b);
}

// Label data per object comes in shards of consecutive ids, each holding whole filing units.
// Index of the last element of sorted that is at most x.
function lastAtMost(sorted, x) {
  let lo = 0, hi = sorted.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (sorted[mid] <= x) lo = mid;
    else hi = mid - 1;
  }
  return lo;
}
const shardOf = (id) => lastAtMost(meta.labels, id);
const shards = new Map();
const requested = new Set();
function requestShard(s) {
  if (requested.has(s)) return;
  requested.add(s);
  fetchData(`labels/${s}.bin`, "arrayBuffer").then((b) => addShard(s, b), () => requested.delete(s));
}
function addShard(s, buf) {
  const start = meta.labels[s];
  const n = (meta.labels[s + 1] ?? N) - start;
  const text = new TextDecoder().decode(new Uint8Array(buf, 16 * n)).split("\n");
  const shard = {
    start,
    gaia: new BigUint64Array(buf, 0, n),
    primary: new Int32Array(buf, 8 * n, n),
    spt: new Uint16Array(buf, 12 * n, n),
    tag: new Uint8Array(buf, 14 * n, n),
    shell: new Uint8Array(buf, 15 * n, n),
    names: text.slice(0, n),
    alternates: text.slice(n),
  };
  shards.set(s, shard);
  shard.primary.forEach((p, k) => {
    if (p < 0) return;
    primaryOf[start + k] = p;
    companionsOf.set(p, [...(companionsOf.get(p) ?? []), start + k]);
  });
  if (shardOf(centre) === s) {
    setSystem();
    fillBox(centreBox, centre, ORIGIN, "from Sol");
  }
  if (selected >= 0 && shardOf(selected) === s) fillLabel();
}

// Every caller runs after the id's shard is in.
const isShell = (id) => shards.get(shardOf(id)).shell[id - meta.labels[shardOf(id)]] === 1;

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
  const shard = shards.get(shardOf(i));
  if (!shard) {
    box.replaceChildren();
    return;
  }
  box.replaceChildren(...coincident(i).map((j) => {
    const k = j - shard.start;
    const d = posOf(j, scratch).distanceTo(ref);
    const type = meta.types[typeCode[j]];
    const spt = meta.spt_table[shard.spt[k]];
    const typeWords = type.replaceAll("_", " ");
    const mag = box === label ? absG[j] + 5 * Math.log10(d / 10) : absG[j];
    const magText = absG[j] >= MISSING_ABS_G || (box === label && d === 0) ? ""
      : `${box === label ? "Mag." : "Abs. mag."} ${mag.toFixed(1).replace(/^-0\.0$/, "0.0")}`;
    const second = [meta.tag_table[shard.tag[k]],
      type === "star" || (spt ?? "").toLowerCase().includes(typeWords) ? "" : typeWords, spt,
      magText, d > 0 ? `${distText(d)} ${suffix}` : ""]
      .filter(Boolean).join(" \u00b7 ");
    const entry = document.createElement("div");
    entry.className = "entry";
    entry.append(textDiv("name", shard.names[k] || `Gaia DR3 ${shard.gaia[k]}`));
    if (shard.alternates[k]) entry.append(textDiv("", `also ${shard.alternates[k]}`));
    if (second) entry.append(textDiv("", second));
    if (meta.planets[j]) entry.append(textDiv("", `planets: ${meta.planets[j].join(", ")}`));
    return entry;
  }));
}

const fillLabel = () => fillBox(label, selected, centrePos, "away");

const projected = new THREE.Vector3();
// Screen position of absolute position p as a CSS translate, or null when it's behind the camera.
function screenTranslate(p) {
  projected.copy(p).project(camera);
  if (projected.z > 1) return null;
  return `translate(${(projected.x + 1) / 2 * innerWidth}px, ${(1 - projected.y) / 2 * innerHeight}px)`;
}

function placeOverlays() {
  const at = selected >= 0 && visible(selected) ? screenTranslate(posOf(selected, posA)) : null;
  mark.hidden = !at;
  if (at) mark.style.transform = at;
  const c = visible(centre) ? screenTranslate(centrePos) : null;
  crosshair.style.display = c ? "" : "none";
  if (c) crosshair.style.transform = c;
  // Not gated on visible(): the ring has to find Sol even where it's too faint to draw or isn't loaded.
  const s = centre !== sol ? screenTranslate(ORIGIN) : null;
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
  // World radius wide enough for the farthest object; the angular filter does the real work.
  raycaster.params.Points.threshold = tolerance * (camera.position.length() + meta.extent);
  const score = (h) => h.distanceToRay / h.distance;
  const hits = raycaster.intersectObjects(files.map((f) => f.points))
    .map((h) => ({ ...h, id: h.object.userData.ids[h.index] }))
    .filter((h) => h.distance > 0 && score(h) <= tolerance && visible(h.id));
  if (!hits.length) return -1;
  const rank = (h) => [apparentMag(h.id), score(h)];
  return hits.reduce((a, b) => {
    const [ma, sa] = rank(a), [mb, sb] = rank(b);
    return mb < ma || (mb === ma && sb < sa) ? b : a;
  }).id;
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
function tryPending() {
  if (pending < 0) return;
  requestShard(shardOf(pending));
  if (slot[pending] >= 0 && shards.has(shardOf(pending))) goTo(pending);
}
let glide = null;
let turn = null; // the camera's view turning toward a shell star; the camera doesn't move
const ease = (t) => t * t * (3 - 2 * t);
const step = new THREE.Vector3();
const turnDir = new THREE.Vector3();
const turnStep = new THREE.Quaternion();
const offset = new THREE.Vector3();
// Camera distance that frames i's system (its tracks around the primary) or its planets' orbits, whichever is
// larger, with margin; VIEW_LY for an object with neither.
function viewDistance(i) {
  const p = primaryOf[i] >= 0 ? primaryOf[i] : i;
  const members = companionsOf.get(p);
  const systemRadius = members ? separation(i, p) + Math.max(...members.map((c) => separation(c, p))) : 0;
  const planetRadius = (m) => separation(i, m) + Math.max(0, ...(meta.orbits[m] ?? [])) * PC_PER_AU;
  const radius = Math.max(systemRadius, ...[p, ...(members ?? [])].map(planetRadius));
  if (!radius) return VIEW_LY / LY_PER_PC;
  const tanHalfFov = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * Math.min(1, camera.aspect);
  return Math.max(MIN_DISTANCE_PC, radius / (SYSTEM_FILL * tanHalfFov));
}
// Draws the companion circles of the centre's system and exempts the centre and its companions from fading,
// once the centre's file and label shard are both in.
function setSystem() {
  if (slot[centre] < 0 || !shards.has(shardOf(centre))) return;
  const primary = primaryOf[centre] >= 0 ? primaryOf[centre] : centre;
  const members = companionsOf.get(primary) ?? [];
  scene.remove(systemTracks);
  systemTracks.geometry.dispose();
  systemTracks.material.dispose();
  systemTracks = makeTracks(members.length, [1, 1, 1]);
  systemTracks.position.copy(origin);
  trackHosts[0] = [systemTracks, members.map(() => primary)];
  const { axisU, axisV, centre: c } = systemTracks.geometry.attributes;
  members.forEach((m, k) => {
    posOf(primary, primaryDir);
    toCompanion.copy(posOf(m, scratch)).sub(primaryDir).toArray(axisU.array, 3 * k);
    scratch.copy(primaryDir).sub(origin).toArray(c.array, 3 * k);
    primaryDir.normalize().cross(toCompanion).toArray(axisV.array, 3 * k);
  });
  markExempt();
}
function markExempt() {
  for (const f of files) {
    f.points.geometry.attributes.exempt.array.fill(0);
    f.points.geometry.attributes.exempt.needsUpdate = true;
  }
  for (const k of [centre, ...(companionsOf.get(centre) ?? [])]) {
    files[slot[k]].points.geometry.attributes.exempt.array[slotIndex[k]] = 1;
  }
}
function goTo(i) {
  centre = i;
  selected = -1;
  pending = -1;
  posOf(i, centrePos);
  uCentre.value.copy(centrePos).sub(origin);
  setSystem();
  glide = turn = null;
  if (isShell(i)) {
    const from = controls.target.clone().sub(camera.position);
    const to = centrePos.clone().sub(camera.position).normalize();
    turn = {
      from: from.clone().normalize(),
      rotation: new THREE.Quaternion().setFromUnitVectors(from.clone().normalize(), to),
      r: from.length(),
      t0: null,
    };
  } else {
    glide = {
      delta: centrePos.clone().sub(controls.target),
      r0: camera.position.distanceTo(controls.target),
      r1: viewDistance(i),
      t0: null, // starting the clock in goTo would move the camera before the first glide frame renders
      e: 0,
    };
  }
  fillBox(centreBox, centre, ORIGIN, "from Sol");
  clearSearch();
}
renderer.domElement.addEventListener("dblclick", (e) => {
  const best = pick(e);
  if (best >= 0) {
    pending = best;
    tryPending();
  }
});

const norm = (s) => s.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase()
  .replace(GREEK_RE, (c) => GREEK[c]).replace(/\s+/g, " ").trim()
  .replace(/\u2212/g, "-").replace(/(?<![^ ])j(?=\d|$)/g, "");
// obj is what a result stands for: an object appears once, but a host and its planets are separate results.
// hostName is the bracketed name of the object an alternate name or planet belongs to.
let index = null; // until search.json arrives
function buildIndex(rows) {
  index = [];
  let obj = N;
  for (const [id, name, alts] of rows) {
    if (name !== null) index.push({ key: norm(name), label: name, i: id, obj: id });
    for (const a of alts) index.push({ key: norm(a), label: a, hostName: name, i: id, obj: id });
    for (const p of meta.planets[id] ?? []) index.push({ key: norm(p), label: p, hostName: name, i: id, obj: obj++ });
  }
}
// null (not fetched), "loading" or "loaded", per file.
let firstSearch = null;
let fullSearch = null;
function loadSearch() {
  if (fullSearch === "loaded") return;
  if (!firstSearch) {
    firstSearch = "loading";
    fetchData("search-first.json", "json").then((rows) => {
      buildIndex(rows);
      firstSearch = "loaded";
      runSearch();
      loadSearch();
    }, () => (firstSearch = null));
  } else if (firstSearch === "loaded" && !fullSearch) {
    fullSearch = "loading";
    fetchData("search.json", "json").then((rows) => {
      buildIndex(rows);
      fullSearch = "loaded";
      runSearch();
    }, () => (fullSearch = null));
  }
}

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
    row.textContent = entry.hostName ? `${entry.label} (${entry.hostName})` : entry.label;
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
  pending = i;
  clearSearch();
  tryPending();
  searchBox.blur();
}
function runSearch() {
  const q = norm(searchBox.value);
  matches = q.length >= 2 && index ? search(q) : [];
  highlight = 0;
  showResults();
}
searchBox.addEventListener("focus", loadSearch);
searchBox.addEventListener("input", () => {
  loadSearch();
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
document.querySelectorAll("#filters button").forEach((b) => {
  const key = b.dataset.hl;
  b.style.setProperty("--tint", `rgb(${HL_TINT[key].map((c) => Math.round(255 * c)).join(",")})`);
  b.addEventListener("click", () => {
    const on = b.getAttribute("aria-pressed") !== "true";
    b.setAttribute("aria-pressed", on);
    hlUniform[key].value = on ? 1 : 0;
    b.blur();
  });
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

// Files by key, with the block each covers; keyOfFile is indexed by file number.
const catalogue = new Map();
const keyOfFile = ["layer"];
const fileStart = [0, manifest.layer]; // first id of each file: a file's objects are consecutive ids
manifest.bands.forEach(({ bright, side, files: blocks }, band) => {
  for (const [i, j, k, n] of blocks) {
    const key = `${band}/${i}_${j}_${k}`;
    keyOfFile.push(key);
    fileStart.push(fileStart[fileStart.length - 1] + n);
    catalogue.set(key, { key, band, bright, half: side / 2, n, centre: [side * i, side * j, side * k] });
  }
});
const loaded = new Set();
const inflight = new Set();
const neededSince = new Map(); // key -> tick when it became needed
let tick = 0;

function addFile(key, buf, n, fileCentre) {
  const local = new Float32Array(buf, 0, 3 * n);
  const bpRp = new Float32Array(buf, 12 * n, n);
  const fileG = new Float32Array(buf, 16 * n, n);
  const ids = new Uint32Array(buf, 20 * n, n);
  const types = new Uint8Array(buf, 24 * n, n);
  const colors = new Float32Array(3 * n);
  const exempt = new Float32Array(n);
  const kinds = new Float32Array(n);
  const hosts = new Float32Array(n);
  const absGAttr = fileG.map((g) => (Number.isNaN(g) ? MISSING_ABS_G : g));
  const fi = files.length;
  for (let j = 0; j < n; j++) {
    const id = ids[j];
    slot[id] = fi;
    slotIndex[id] = j;
    typeCode[id] = types[j];
    kinds[j] = types[j];
    hosts[j] = meta.planets[id] ? 1 : 0;
    absG[id] = absGAttr[j];
    colors.set(bpRpColor(bpRp[j]), 3 * j);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(new Float32Array(3 * n), 3));
  geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  geometry.setAttribute("absG", new THREE.BufferAttribute(absGAttr, 1));
  geometry.setAttribute("exempt", new THREE.BufferAttribute(exempt, 1));
  geometry.setAttribute("kind", new THREE.BufferAttribute(kinds, 1));
  geometry.setAttribute("host", new THREE.BufferAttribute(hosts, 1));
  const points = new THREE.Points(geometry, material);
  points.userData.ids = ids;
  const file = { ids, local, centre: fileCentre, points };
  files.push(file);
  placeFile(file);
  scene.add(points);
  loaded.add(key);
  fillPlanetTracks(fi);
  if (slot[centre] === fi) {
    setSystem();
    fillBox(centreBox, centre, ORIGIN, "from Sol");
  }
}

// Keys of the files the camera needs: the layer, and each band file whose block comes within the visibility
// radius of the band's bright edge of the camera and within the view range of the centre.
function neededFiles(cameraPos, centrePosition, mLim, viewRange) {
  const needed = new Set(["layer"]);
  const blockDistance = (p, c, half) => Math.hypot(
    Math.max(Math.abs(p.x - c[0]) - half, 0), Math.max(Math.abs(p.y - c[1]) - half, 0), Math.max(Math.abs(p.z - c[2]) - half, 0));
  for (const e of catalogue.values()) {
    if (blockDistance(cameraPos, e.centre, e.half) <= 10 ** ((mLim - e.bright + 5) / 5)
      && blockDistance(centrePosition, e.centre, e.half) <= viewRange) needed.add(e.key);
  }
  return needed;
}

// Starts fetches up to MAX_INFLIGHT: the pending result's file first, then bright bands, then the files that
// became needed most recently.
function pump(needed) {
  const first = pending >= 0 ? keyOfFile[lastAtMost(fileStart, pending)] : null;
  if (first) needed.add(first);
  for (const key of neededSince.keys()) if (!needed.has(key)) neededSince.delete(key);
  const queue = [];
  for (const key of needed) {
    if (loaded.has(key) || inflight.has(key)) continue;
    if (!neededSince.has(key)) neededSince.set(key, ++tick);
    queue.push(catalogue.get(key));
  }
  queue.sort((a, b) => (b.key === first) - (a.key === first) || a.band - b.band || neededSince.get(b.key) - neededSince.get(a.key));
  for (const e of queue.slice(0, MAX_INFLIGHT - inflight.size)) {
    neededSince.delete(e.key);
    inflight.add(e.key);
    fetchData(`bands/${e.key}.bin`, "arrayBuffer").then((b) => {
      inflight.delete(e.key);
      addFile(e.key, b, e.n, e.centre);
    }, () => inflight.delete(e.key));
  }
}

addFile("layer", layerBuf, manifest.layer, [0, 0, 0]);

let lastFrame = performance.now();
renderer.setAnimationLoop((now) => {
  const dt = (now - lastFrame) / 1000;
  lastFrame = now;
  // OrbitControls moves the camera between frames; a turn must start from the clamped position.
  if (camera.position.length() > meta.radius) camera.position.setLength(meta.radius);
  if (!turn) rotateHeld(dt);
  if (turn) {
    turn.t0 ??= performance.now();
    const t = Math.min((performance.now() - turn.t0) / GLIDE_MS, 1);
    const dir = turnDir.copy(turn.from).applyQuaternion(turnStep.identity().slerp(turn.rotation, ease(t)));
    // Distance along dir from the camera to the sphere; the target stays within 1 pc of it.
    const b = camera.position.dot(dir);
    const s = Math.sqrt(Math.max(b * b - camera.position.lengthSq() + meta.radius ** 2, 0)) - b;
    controls.target.copy(camera.position).addScaledVector(dir, Math.min(turn.r, s + 1));
    controls.update();
    if (t === 1) turn = null;
  }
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
  if (camera.position.length() > meta.radius) camera.position.setLength(meta.radius);
  pump(neededFiles(camera.position, centrePos, settings.M_LIM, range));
  // Asks for the centre's, selected's and pending's shards; one already requested or loaded costs nothing.
  requestShard(shardOf(centre));
  if (selected >= 0) requestShard(shardOf(selected));
  tryPending();
  const targetDist = camera.position.distanceTo(controls.target);
  if (origin.distanceTo(controls.target) > REBASE_FACTOR * targetDist) rebase(controls.target);
  // A fixed near plane would clip the target once the camera is closer than it (minimum distance is 0.05 AU).
  camera.near = Math.min(NEAR_PC, targetDist / 100);
  camera.updateProjectionMatrix();
  renderer.render(scene, camera);
  placeOverlays();
  placeScale(targetDist);
});
