import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

const TYPE_COLORS = [[0.95, 0.9, 0.78], [0.8, 0.38, 0.17], [0.44, 0.72, 1.0]];
const NEUTRAL = [0.5, 0.5, 0.5];
const BP_RP_STOPS = [
  [-0.4, [0.61, 0.70, 1.0]],
  [0.3, [0.95, 0.96, 1.0]],
  [0.8, [1.0, 0.93, 0.7]],
  [1.5, [1.0, 0.7, 0.4]],
  [3.0, [1.0, 0.4, 0.25]],
];
const DEFAULTS = { STAR_PX: 6, GLOW: 4, M_GLOW: 8, I_FLOOR: 0.1, M_SAT: 1, M_LIM: 12 };
const SETTINGS_KEY = "known-volume-settings";
const MISSING_ABS_G = 99; // sentinel: NaN isn't reliable in GLSL
const MIN_DISTANCE_PC = 0.03066; // 0.1 ly
const LY_PER_PC = 3.26156;
const AU_PER_LY = 63241;
const PICK_PX = 8;
const GLIDE_MS = 600;
const KEY_ZOOM = 0.8; // camera distance factor per Page Up
const VIEW_LY = 1; // camera distance from a double-clicked object after the glide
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
  uniform float uPx;
  uniform float uMode;
  uniform vec3 uCentre;
  uniform float uRange;
  uniform float STAR_PX, GLOW, M_GLOW, I_FLOOR, M_SAT, M_LIM;
  varying vec3 vColor;
  varying float vI;
  void main() {
    if (distance(position, uCentre) > uRange) {
      gl_Position = vec4(0.0, 0.0, 2.0, 1.0); // outside the clip volume, so the point isn't drawn
      return;
    }
    vColor = color;
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    if (uMode < 0.5) {
      vI = 1.0;
      gl_PointSize = clamp(300.0 / -mv.z, 1.5, 24.0) * uPx;
    } else {
      float d = max(length(mv.xyz), 1e-6);
      float m = absG + 5.0 * log2(d / 10.0) * 0.30103;
      vI = absG >= 90.0 ? I_FLOOR
        : m > M_LIM ? 0.0
        : I_FLOOR + (1.0 - I_FLOOR) * clamp((M_LIM - m) / (M_LIM - M_SAT), 0.0, 1.0);
      gl_PointSize = STAR_PX * (1.0 + (GLOW - 1.0) * clamp((M_GLOW - m) / (M_GLOW - M_SAT), 0.0, 1.0)) * uPx;
    }
    gl_Position = projectionMatrix * mv;
  }`;
const fragment = `
  uniform float uMode;
  varying vec3 vColor;
  varying float vI;
  void main() {
    float r = length(gl_PointCoord - 0.5);
    if (uMode < 0.5) {
      if (r > 0.5) discard;
      gl_FragColor = vec4(vColor, 1.0);
    } else {
      gl_FragColor = vec4(vColor * vI * exp(-16.0 * r * r), 1.0);
    }
  }`;
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(devicePixelRatio);
renderer.setSize(innerWidth, innerHeight);
document.body.appendChild(renderer.domElement);

const camera = new THREE.PerspectiveCamera(50, innerWidth / innerHeight, 0.01, 2000);
camera.up.set(0, 0, 1);
camera.position.set(70, -70, 40);
const controls = new OrbitControls(camera, renderer.domElement);
controls.minDistance = MIN_DISTANCE_PC;
controls.maxDistance = 1000;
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
scene.add(new THREE.AxesHelper(10));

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

const [buf, meta] = await Promise.all([
  fetch("data/points.bin").then((r) => r.arrayBuffer()),
  fetch("data/meta.json").then((r) => r.json()),
]);
const N = meta.count;
const pos = new Float32Array(buf, 0, 3 * N);
const bpRp = new Float32Array(buf, 12 * N, N);
const absG = new Float32Array(buf, 16 * N, N).map((g) => (Number.isNaN(g) ? MISSING_ABS_G : g));
const typeCode = new Uint8Array(buf, 20 * N, N);

const colors = new Float32Array(3 * N);
const geometry = new THREE.BufferGeometry();
geometry.setAttribute("position", new THREE.BufferAttribute(pos, 3));
geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
geometry.setAttribute("absG", new THREE.BufferAttribute(absG, 1));
const material = new THREE.ShaderMaterial({
  vertexShader: vertex,
  fragmentShader: fragment,
  uniforms: { uPx: { value: devicePixelRatio }, uMode: { value: 0 },
    uCentre: { value: new THREE.Vector3() }, uRange: { value: NO_LIMIT },
    ...Object.fromEntries(Object.keys(settings).map((k) => [k, { value: settings[k] }])) },
});
const points = new THREE.Points(geometry, material);
scene.add(points);

let mode = "type";
function encode(m) {
  mode = m;
  for (let i = 0; i < N; i++) colors.set(m === "type" ? TYPE_COLORS[typeCode[i]] : bpRpColor(bpRp[i]), 3 * i);
  geometry.attributes.color.needsUpdate = true;
  const stellar = m === "stellar";
  material.uniforms.uMode.value = stellar ? 1 : 0;
  material.blending = stellar ? THREE.AdditiveBlending : THREE.NormalBlending;
  material.transparent = stellar;
  material.depthWrite = !stellar;
}
encode("stellar");
document.querySelectorAll("input[name=enc]").forEach((el) =>
  el.addEventListener("change", () => encode(el.value)));

const raycaster = new THREE.Raycaster();

// Apparent magnitude from the camera, as the shader computes it; Infinity when there's no magnitude.
function apparentMag(i) {
  if (absG[i] >= 90) return Infinity;
  const d = Math.max(Math.hypot(pos[3 * i] - camera.position.x, pos[3 * i + 1] - camera.position.y,
    pos[3 * i + 2] - camera.position.z), 1e-6);
  return absG[i] + 5 * Math.log2(d / 10) * 0.30103;
}
const drawn = (i) => absG[i] >= 90 || apparentMag(i) <= settings.M_LIM;

let centre = meta.name.indexOf("Sol");
let selected = -1;
let range = NO_LIMIT;
material.uniforms.uCentre.value.fromArray(pos, 3 * centre);
const inRange = (i) => Math.hypot(pos[3 * i] - pos[3 * centre], pos[3 * i + 1] - pos[3 * centre + 1],
  pos[3 * i + 2] - pos[3 * centre + 2]) <= range;
const visible = (i) => inRange(i) && (mode === "type" || drawn(i));

const centreBox = document.getElementById("centre");
const label = document.getElementById("label");
const mark = document.getElementById("mark");
const crosshair = document.getElementById("crosshair");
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
    const second = [meta.tag[j], type === "star" ? "" : type.replaceAll("_", " "), meta.spt[j],
      absG[j] < MISSING_ABS_G ? `Mag ${absG[j].toFixed(1).replace(/^-0\.0$/, "0.0")}` : "", d > 0 ? `${distText(d)} ${suffix}` : ""]
      .filter(Boolean).join(" \u00b7 ");
    const entry = document.createElement("div");
    entry.className = "entry";
    entry.append(textDiv("name", meta.name[j]));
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
}

function pick(event) {
  const rect = renderer.domElement.getBoundingClientRect();
  const ndc = new THREE.Vector2(
    ((event.clientX - rect.left) / rect.width) * 2 - 1,
    -((event.clientY - rect.top) / rect.height) * 2 + 1);
  raycaster.setFromCamera(ndc, camera);
  const px = mode === "stellar" ? Math.max(PICK_PX, settings.STAR_PX * settings.GLOW / 2) : PICK_PX;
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
function goTo(i) {
  centre = i;
  selected = -1;
  material.uniforms.uCentre.value.fromArray(pos, 3 * i);
  glide = {
    delta: new THREE.Vector3().fromArray(pos, 3 * i).sub(controls.target),
    r0: camera.position.distanceTo(controls.target),
    t0: performance.now(),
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
  .replace(GREEK_RE, (c) => GREEK[c]).replace(/\s+/g, " ").trim();
// Brightness as seen from Sol orders the results; Sol's distance of 0 puts it first.
const solMag = Array.from({ length: N }, (_, i) =>
  absG[i] + 5 * Math.log10(Math.hypot(pos[3 * i], pos[3 * i + 1], pos[3 * i + 2]) / 10));
const index = meta.name.map((name, i) => ({ key: norm(name), name, i }));
for (const [host, names] of Object.entries(meta.planets)) {
  for (const p of names) index.push({ key: norm(p), name: `${p} (${meta.name[host]})`, i: Number(host) });
}
index.sort((a, b) => solMag[a.i] - solMag[b.i]);

function search(q) {
  const buckets = [[], [], []]; // exact, prefix, substring
  for (const entry of index) {
    const at = entry.key.indexOf(q);
    if (at < 0) continue;
    const bucket = buckets[entry.key === q ? 0 : at === 0 ? 1 : 2];
    if (bucket.length < MAX_RESULTS) bucket.push(entry);
  }
  return buckets.flat().slice(0, MAX_RESULTS);
}

const searchBox = document.getElementById("search");
const results = document.getElementById("results");
let matches = [];
let highlight = 0;
function showResults() {
  results.replaceChildren(...matches.map((entry, k) => {
    const row = document.createElement("li");
    row.textContent = entry.name;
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
searchBox.addEventListener("input", () => {
  const q = norm(searchBox.value);
  matches = q.length >= 2 ? search(q) : [];
  highlight = 0;
  showResults();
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
});

renderer.setAnimationLoop(() => {
  if (glide) {
    const t = Math.min((performance.now() - glide.t0) / GLIDE_MS, 1);
    const e = ease(t);
    step.copy(glide.delta).multiplyScalar(e - glide.e);
    offset.subVectors(camera.position, controls.target);
    controls.target.add(step);
    const r = glide.r0 + (VIEW_LY / LY_PER_PC - glide.r0) * e;
    camera.position.copy(controls.target).add(offset.setLength(r));
    controls.update();
    glide.e = e;
    if (t === 1) glide = null;
  }
  renderer.render(scene, camera);
  placeOverlays();
});
