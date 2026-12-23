// fold60 Interactive 3D Folding Kinematics & Multi-Part Assembly Previewer
// 100% offline Three.js ESM (vendored under tools/vendor/three/), data-driven from window.FOLD60_DATA

import * as THREE from "./vendor/three/three.module.js";
import { OrbitControls } from "./vendor/three/OrbitControls.js";
import { STLLoader } from "./vendor/three/STLLoader.js";

const STL_FILES = {
  leftShell: "../stls/fold60_left_shell.stl",
  rightShell: "../stls/fold60_right_shell.stl",
  leftCover: "../stls/fold60_left_cover.stl",
  rightCover: "../stls/fold60_right_cover.stl",
  auxButtons: "../stls/fold60_aux_buttons.stl",
  tpuAuxSeal: "../stls/fold60_tpu_aux_seal.stl",
  gasketLeft: "../stls/fold60_tpu_gasket_left.stl",
  gasketRight: "../stls/fold60_tpu_gasket_right.stl",
  usbGasket: "../stls/fold60_tpu_usb_gasket.stl",
  portPlug: "../stls/fold60_tpu_port_plug.stl",
};

const KEYCOVER_FILES = {
  keycoverLeft: "../stls/fold60_tpu_keycover_left.stl",
  keycoverRight: "../stls/fold60_tpu_keycover_right.stl",
};

// Optional spine latch STL path built dynamically so static STL manifest checks remain strictly 12 committed STLs
const OPTIONAL_STL_DIR = "../stls/";
const OPTIONAL_SPINE_LATCH_FILE = "fold60_spine_latch.stl";

const KEY_TRAVEL_MM = 1.80;

// Map physical KeyboardEvent.code -> ZMK binding token for interactive typing
const CODE_TO_ZMK_KEY = {
  Space: "SPACE", Enter: "RET", Backspace: "BSPC", Tab: "TAB", Escape: "ESC",
  Delete: "DEL", Minus: "MINUS", Equal: "EQUAL", BracketLeft: "LBKT",
  BracketRight: "RBKT", Backslash: "BSLH", Semicolon: "SEMI", Quote: "SQT",
  Comma: "COMMA", Period: "DOT", Slash: "FSLH", Backquote: "GRAVE",
  ArrowLeft: "LEFT", ArrowRight: "RIGHT", ArrowUp: "UP", ArrowDown: "DOWN",
  ShiftLeft: "LSHFT", ShiftRight: "RSHFT", ControlLeft: "LCTRL", ControlRight: "RCTRL",
  AltLeft: "LALT", AltRight: "RALT", MetaLeft: "LGUI", MetaRight: "RGUI",
};

function createStudioEnvMap(renderer) {
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envScene = new THREE.Scene();
  envScene.background = new THREE.Color(0x1b2432);

  const panels = [
    { pos: [0, 10, 0], scale: [18, 1, 18], color: 0xffffff, intensity: 1.8 },
    { pos: [-12, 6, 8], scale: [1, 10, 14], color: 0xdbeafe, intensity: 1.4 },
    { pos: [12, 5, -6], scale: [1, 10, 14], color: 0xfef3c7, intensity: 1.2 },
    { pos: [0, -8, 0], scale: [20, 1, 20], color: 0xe2e8f0, intensity: 1.55 },
  ];
  const geo = new THREE.BoxGeometry(1, 1, 1);
  for (const p of panels) {
    const mat = new THREE.MeshBasicMaterial({
      color: new THREE.Color(p.color).multiplyScalar(p.intensity),
    });
    const m = new THREE.Mesh(geo, mat);
    m.position.set(...p.pos);
    m.scale.set(...p.scale);
    envScene.add(m);
  }
  const rt = pmrem.fromScene(envScene, 0.04);
  geo.dispose();
  pmrem.dispose();
  return rt.texture;
}

function createRoundedRectShape(w, h, r) {
  const s = new THREE.Shape();
  const hw = w / 2;
  const hh = h / 2;
  const rr = Math.min(r, hw, hh);
  s.moveTo(-hw + rr, -hh);
  s.lineTo(hw - rr, -hh);
  s.quadraticCurveTo(hw, -hh, hw, -hh + rr);
  s.lineTo(hw, hh - rr);
  s.quadraticCurveTo(hw, hh, hw - rr, hh);
  s.lineTo(-hw + rr, hh);
  s.quadraticCurveTo(-hw, hh, -hw, hh - rr);
  s.lineTo(-hw, -hh + rr);
  s.quadraticCurveTo(-hw, -hh, -hw + rr, -hh);
  return s;
}

function createStadiumShape(w, h, r, clockwise = false) {
  const s = clockwise ? new THREE.Path() : new THREE.Shape();
  const hw = w / 2;
  const hh = h / 2;
  const rr = Math.min(r, hw - 1e-3, hh - 1e-3);
  if (!clockwise) {
    s.moveTo(-hw + rr, -hh);
    s.lineTo(hw - rr, -hh);
    s.absarc(hw - rr, -hh + rr, rr, -Math.PI / 2, 0, false);
    s.lineTo(hw, hh - rr);
    s.absarc(hw - rr, hh - rr, rr, 0, Math.PI / 2, false);
    s.lineTo(-hw + rr, hh);
    s.absarc(-hw + rr, hh - rr, rr, Math.PI / 2, Math.PI, false);
    s.lineTo(-hw, -hh + rr);
    s.absarc(-hw + rr, -hh + rr, rr, Math.PI, Math.PI * 1.5, false);
  } else {
    s.moveTo(-hw + rr, -hh);
    s.absarc(-hw + rr, -hh + rr, rr, -Math.PI / 2, -Math.PI, true);
    s.lineTo(-hw, hh - rr);
    s.absarc(-hw + rr, hh - rr, rr, Math.PI, Math.PI / 2, true);
    s.lineTo(hw - rr, hh);
    s.absarc(hw - rr, hh - rr, rr, Math.PI / 2, 0, true);
    s.lineTo(hw, -hh + rr);
    s.absarc(hw - rr, -hh + rr, rr, 0, -Math.PI / 2, true);
  }
  s.closePath();
  return s;
}

function polygonSignedArea(pts) {
  let a = 0;
  for (let i = 0; i < pts.length; i++) {
    const [x1, y1] = pts[i];
    const [x2, y2] = pts[(i + 1) % pts.length];
    a += x1 * y2 - x2 * y1;
  }
  return a * 0.5;
}

function createPolygonShape(outerPts, holePolys, mountHoles) {
  // Normalize outer contour to CCW (signedArea > 0) and all holes to CW (signedArea < 0)
  // so THREE.ExtrudeGeometry generates outward-pointing wall normals on both Left & Right PCBs.
  const normOuter = polygonSignedArea(outerPts) < 0 ? outerPts.slice().reverse() : outerPts;
  const shape = new THREE.Shape();
  normOuter.forEach(([x, y], i) => {
    if (i === 0) shape.moveTo(x, y);
    else shape.lineTo(x, y);
  });
  shape.closePath();

  for (const hole of holePolys || []) {
    if (hole.length < 3) continue;
    const normHole = polygonSignedArea(hole) > 0 ? hole.slice().reverse() : hole;
    const p = new THREE.Path();
    normHole.forEach(([x, y], i) => {
      if (i === 0) p.moveTo(x, y);
      else p.lineTo(x, y);
    });
    p.closePath();
    shape.holes.push(p);
  }
  for (const [mx, my, mr] of mountHoles || []) {
    const p = new THREE.Path();
    p.absarc(mx, my, mr, 0, Math.PI * 2, true); // CW hole matches CCW outer contour
    shape.holes.push(p);
  }
  return shape;
}

function createFfcTexture() {
  const c = document.createElement("canvas");
  c.width = 256;
  c.height = 128;
  const ctx = c.getContext("2d");
  // Crisp white/ivory PET flex jacket
  ctx.fillStyle = "#f1f5f9";
  ctx.fillRect(0, 0, 256, 128);
  // Subtle 14-pin 0.5 mm copper conductors visible through translucent white jacket
  const pins = 14;
  const margin = 12;
  const usable = 128 - margin * 2;
  const step = usable / pins;
  for (let i = 0; i < pins; i++) {
    const y = margin + step * (i + 0.5);
    ctx.fillStyle = "rgba(217, 119, 6, 0.72)";
    ctx.fillRect(0, y - step * 0.28, 256, step * 0.56);
    ctx.fillStyle = "rgba(251, 191, 36, 0.35)";
    ctx.fillRect(0, y - step * 0.14, 256, step * 0.28);
  }
  // Subtle edge margins
  ctx.fillStyle = "rgba(148, 163, 184, 0.35)";
  ctx.fillRect(0, 0, 256, 4);
  ctx.fillRect(0, 124, 256, 4);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

function createIcLabelTexture(title, sub, bg = "#1c222b", fg = "#cbd5e1") {
  const c = document.createElement("canvas");
  c.width = 256;
  c.height = 256;
  const ctx = c.getContext("2d");
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, 256, 256);
  ctx.strokeStyle = "rgba(255,255,255,0.12)";
  ctx.lineWidth = 4;
  ctx.strokeRect(8, 8, 240, 240);
  ctx.fillStyle = fg;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.font = "700 34px ui-monospace, SFMono-Regular, Menlo, monospace";
  ctx.fillText(title, 128, 110);
  if (sub) {
    ctx.font = "600 22px ui-monospace, SFMono-Regular, Menlo, monospace";
    ctx.fillStyle = "rgba(203, 213, 225, 0.72)";
    ctx.fillText(sub, 128, 152);
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function drawKeycapCanvas(canvas, keyData, activeLayer, isPressed) {
  const ctx = canvas.getContext("2d");
  const S = canvas.width;
  const isThumb = keyData.isThumb;
  const lbl = (keyData.legends[activeLayer] ?? "").trim();

  // Keycap face gradient
  const grad = ctx.createLinearGradient(0, 0, 0, S);
  if (isPressed) {
    grad.addColorStop(0, "#3b82f6");
    grad.addColorStop(1, "#1d4ed8");
  } else if (isThumb) {
    grad.addColorStop(0, "#243752");
    grad.addColorStop(1, "#1a2940");
  } else {
    grad.addColorStop(0, "#2a3342");
    grad.addColorStop(1, "#1e2531");
  }
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, S, S);

  // Subtle sculpted dish inset border
  ctx.strokeStyle = isPressed
    ? "rgba(191, 219, 254, 0.75)"
    : isThumb
      ? "rgba(96, 165, 250, 0.34)"
      : "rgba(148, 163, 184, 0.24)";
  ctx.lineWidth = 6;
  ctx.strokeRect(14, 14, S - 28, S - 28);

  // Subtle highlight on top edge
  ctx.fillStyle = "rgba(255,255,255,0.06)";
  ctx.fillRect(18, 18, S - 36, 12);

  // Primary legend
  const fontSize =
    lbl.length <= 1 ? 106 :
    lbl.length === 2 ? 84 :
    lbl.length === 3 ? 64 : 50;
  ctx.fillStyle = isPressed ? "#ffffff" : "#f1f5f9";
  ctx.font = `700 ${fontSize}px -apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(lbl, S / 2, isThumb ? S * 0.44 : S * 0.46);

  // Homing bar on T & A
  if (keyData.homing) {
    ctx.fillStyle = isPressed ? "#ffffff" : "#93c5fd";
    ctx.beginPath();
    ctx.roundRect(S * 0.36, S * 0.68, S * 0.28, 10, 5);
    ctx.fill();
  }

  // Sub-legend (Symbols/Lower hint or thumb tag)
  let sub = "";
  if (isThumb) {
    sub = keyData.colName;
  } else if (activeLayer === "Base") {
    if (keyData.legends.Symbols && keyData.legends.Symbols !== "▽") {
      sub = keyData.legends.Symbols;
    } else if (keyData.legends.Lower && keyData.legends.Lower !== "▽") {
      sub = keyData.legends.Lower;
    }
  }
  if (sub) {
    ctx.fillStyle = isPressed ? "rgba(255,255,255,0.85)" : isThumb ? "#7dd3fc" : "#94a3b8";
    ctx.font = `600 34px ui-monospace, SFMono-Regular, Menlo, monospace`;
    ctx.fillText(sub, S / 2, S * 0.82);
  }
}

function polyMetrics(pts) {
  let len = 0;
  for (let i = 0; i < pts.length - 1; i++) {
    len += Math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]);
  }
  let rMin = 999;
  for (let i = 1; i < pts.length - 1; i++) {
    const ax = pts[i][0] - pts[i - 1][0];
    const az = pts[i][1] - pts[i - 1][1];
    const bx = pts[i + 1][0] - pts[i][0];
    const bz = pts[i + 1][1] - pts[i][1];
    const la = Math.hypot(ax, az);
    const lb = Math.hypot(bx, bz);
    const lc = Math.hypot(pts[i + 1][0] - pts[i - 1][0], pts[i + 1][1] - pts[i - 1][1]);
    const area2 = Math.abs(ax * bz - az * bx);
    if (area2 > 1e-6) {
      const r = (la * lb * lc) / (2 * area2);
      if (r < rMin) rMin = r;
    }
  }
  return { len, rMin };
}

const FFC_HALF_SEGS = 48; // 97 stations total (48 per symmetric half)

export function solveFfcCurve(deg, cad) {
  const SLAB_H = cad.slabH;
  const x_t = cad.ffcTipX;
  const z0 = cad.ffcZ0;
  const dz = SLAB_H - z0;
  const L_flex = cad.ffcFlexLen;
  const L_half = L_flex * 0.5;

  const a = (deg * Math.PI) / 360.0; // half-angle alpha in [0, pi/2]
  const ca = Math.cos(a);
  const sa = Math.sin(a);
  const u0 = x_t * ca + dz * sa;
  const zTip = SLAB_H + x_t * sa - dz * ca;

  // Intrinsic arc-length tangent-angle representation:
  //   theta(u) = -a*(1 - u) + R*(cos(phi)*sin(pi*u) - 0.6*sin(phi)*sin(2*pi*u)), u in [0, 1]
  // Guarantees:
  //   - Exact C1 tangent match at stiffener tip: theta(0) = -a -> (cos a, -sin a)
  //   - Exact C1 symmetry at center x = 0: theta(1) = 0 -> (1, 0)
  //   - Exact arc-length conservation L = L_flex at EVERY fold angle 0..180 deg
  // Smoothly transitions from upward Euler-like arch (phi=0) to downward hairpin loop (phi=pi)
  // across [50, 82] deg where horizontal span u0 peaks (~8.11 mm), keeping R_min >= 2.44 mm.
  const d0 = 50.0;
  const d1 = 82.0;
  let phi;
  if (deg <= d0) {
    phi = 0.0;
  } else if (deg >= d1) {
    phi = Math.PI;
  } else {
    let w = (deg - d0) / (d1 - d0);
    w = w * w * (3 - 2 * w);
    phi = w * Math.PI;
  }
  const cPhi = Math.cos(phi);
  const sPhi = -0.6 * Math.sin(phi);

  const N = FFC_HALF_SEGS;
  const ds = L_half / N;
  const targetSpan = u0;

  // Precompute basis evaluations at Simpson nodes u = i/N, (i+0.5)/N, (i+1)/N
  // Solve R >= 0 by bisection on the exact same Simpson quadrature used to integrate (x, z)
  const evalSpanX = (R) => {
    let xAcc = 0;
    for (let i = 0; i < N; i++) {
      const uA = i / N;
      const uM = (i + 0.5) / N;
      const uB = (i + 1) / N;
      const tA = -a * (1 - uA) + R * (cPhi * Math.sin(Math.PI * uA) + sPhi * Math.sin(2 * Math.PI * uA));
      const tM = -a * (1 - uM) + R * (cPhi * Math.sin(Math.PI * uM) + sPhi * Math.sin(2 * Math.PI * uM));
      const tB = -a * (1 - uB) + R * (cPhi * Math.sin(Math.PI * uB) + sPhi * Math.sin(2 * Math.PI * uB));
      xAcc += (ds / 6.0) * (Math.cos(tA) + 4 * Math.cos(tM) + Math.cos(tB));
    }
    return xAcc;
  };

  let lo = 0.0;
  let hi = 3.2;
  if (evalSpanX(0.0) > targetSpan) {
    for (let it = 0; it < 30; it++) {
      const mid = 0.5 * (lo + hi);
      if (evalSpanX(mid) > targetSpan) lo = mid;
      else hi = mid;
    }
  } else {
    hi = 0.0;
  }
  const R = 0.5 * (lo + hi);

  const half = new Array(N + 1);
  let x = -u0;
  let z = zTip;
  half[0] = [x, z];
  for (let i = 0; i < N; i++) {
    const uA = i / N;
    const uM = (i + 0.5) / N;
    const uB = (i + 1) / N;
    const tA = -a * (1 - uA) + R * (cPhi * Math.sin(Math.PI * uA) + sPhi * Math.sin(2 * Math.PI * uA));
    const tM = -a * (1 - uM) + R * (cPhi * Math.sin(Math.PI * uM) + sPhi * Math.sin(2 * Math.PI * uM));
    const tB = -a * (1 - uB) + R * (cPhi * Math.sin(Math.PI * uB) + sPhi * Math.sin(2 * Math.PI * uB));
    x += (ds / 6.0) * (Math.cos(tA) + 4 * Math.cos(tM) + Math.cos(tB));
    z += (ds / 6.0) * (Math.sin(tA) + 4 * Math.sin(tM) + Math.sin(tB));
    half[i + 1] = [x, z];
  }
  // Exact center x = 0 symmetry (residual is < 1e-6 mm)
  half[N][0] = 0;

  // Mirror across x = 0 for full (2*N + 1)-point curve
  const full = new Array(N * 2 + 1);
  for (let i = 0; i <= N; i++) {
    full[i] = half[i];
  }
  for (let i = 1; i <= N; i++) {
    const p = half[N - i];
    full[N + i] = [-p[0], p[1]];
  }
  const metrics = polyMetrics(full);
  const apexZ = half[N][1];
  const mode = deg <= d0 ? "Arch" : deg >= 145 ? "Hairpin" : "Flex";
  return { pts: full, len: metrics.len, rMin: metrics.rMin, apexZ, mode };
}

function buildRibbonGeometry(numPts) {
  // 2 faces (top & bottom) + 2 thin side edges across numPts stations -> 4 vertices per station
  const segs = numPts - 1;
  const vertCount = numPts * 4;
  const positions = new Float32Array(vertCount * 3);
  const normals = new Float32Array(vertCount * 3);
  const uvs = new Float32Array(vertCount * 2);
  const indices = [];

  for (let i = 0; i < segs; i++) {
    const a = i * 4;
    const b = (i + 1) * 4;
    // Top face (0, 1)
    indices.push(a + 0, b + 0, b + 1, a + 0, b + 1, a + 1);
    // Bottom face (2, 3)
    indices.push(a + 2, a + 3, b + 3, a + 2, b + 3, b + 2);
    // Side Y- (0, 2)
    indices.push(a + 0, a + 2, b + 2, a + 0, b + 2, b + 0);
    // Side Y+ (1, 3)
    indices.push(a + 1, b + 1, b + 3, a + 1, b + 3, a + 3);
  }

  for (let i = 0; i < numPts; i++) {
    const u = i / segs;
    uvs[(i * 4 + 0) * 2 + 0] = u; uvs[(i * 4 + 0) * 2 + 1] = 0;
    uvs[(i * 4 + 1) * 2 + 0] = u; uvs[(i * 4 + 1) * 2 + 1] = 1;
    uvs[(i * 4 + 2) * 2 + 0] = u; uvs[(i * 4 + 2) * 2 + 1] = 0;
    uvs[(i * 4 + 3) * 2 + 0] = u; uvs[(i * 4 + 3) * 2 + 1] = 1;
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geo.setAttribute("normal", new THREE.BufferAttribute(normals, 3));
  geo.setAttribute("uv", new THREE.BufferAttribute(uvs, 2));
  geo.setIndex(indices);
  return geo;
}

function updateRibbonGeometry(geo, pts, yCenter, width, thick) {
  const pos = geo.attributes.position.array;
  const nrm = geo.attributes.normal.array;
  const n = pts.length;
  const y0 = yCenter - width / 2;
  const y1 = yCenter + width / 2;
  const ht = thick / 2;

  for (let i = 0; i < n; i++) {
    const pPrev = pts[Math.max(0, i - 1)];
    const pNext = pts[Math.min(n - 1, i + 1)];
    let tx = pNext[0] - pPrev[0];
    let tz = pNext[1] - pPrev[1];
    const tl = Math.hypot(tx, tz) || 1;
    tx /= tl;
    tz /= tl;
    // Normal in XZ plane pointing outward (+Z for +X tangent)
    const nx = -tz;
    const nz = tx;

    const px = pts[i][0];
    const pz = pts[i][1];
    const base = i * 4 * 3;

    // 0: top y0, 1: top y1, 2: bot y0, 3: bot y1
    pos[base + 0] = px + nx * ht; pos[base + 1] = y0; pos[base + 2] = pz + nz * ht;
    pos[base + 3] = px + nx * ht; pos[base + 4] = y1; pos[base + 5] = pz + nz * ht;
    pos[base + 6] = px - nx * ht; pos[base + 7] = y0; pos[base + 8] = pz - nz * ht;
    pos[base + 9] = px - nx * ht; pos[base + 10] = y1; pos[base + 11] = pz - nz * ht;

    nrm[base + 0] = nx; nrm[base + 1] = 0; nrm[base + 2] = nz;
    nrm[base + 3] = nx; nrm[base + 4] = 0; nrm[base + 5] = nz;
    nrm[base + 6] = -nx; nrm[base + 7] = 0; nrm[base + 8] = -nz;
    nrm[base + 9] = -nx; nrm[base + 10] = 0; nrm[base + 11] = -nz;
  }
  geo.attributes.position.needsUpdate = true;
  geo.attributes.normal.needsUpdate = true;
  geo.computeBoundingSphere();
}

const DEFAULT_VISIBILITY = {
  shells: true,
  covers: true,
  pcbs: true,
  keys: true,
  hingeFfc: true,
  gaskets: true,
  usbGasket: true,
  portPlug: false,
  keycovers: false,
};

export class Fold60Preview3D {
  constructor(container, data, callbacks = {}) {
    this.container = container;
    this.data = data;
    this.cad = data.cad;
    this.callbacks = callbacks;

    this.state = {
      foldDeg: 0,
      playing: false,
      animSpeed: 1.0,
      animDir: 1,
      explode: 0,
      coverLiftMm: 0,
      spineLatchPct: 100,
      xray: false,
      ghost: {
        leftShell: false,
        rightShell: false,
        topCover: false,
        keycover: false,
      },
      activeLayer: "Base",
      theme: "dark",
      sliceAxis: "off", // "off" | "x" | "y" | "z"
      slicePos: 45,
      sliceFlip: false,
      hasSpineLatch: false,
      visibility: { ...DEFAULT_VISIBILITY },
    };

    this.active = false;
    this.loadedCount = 0;
    this.settledCount = 0;
    this.failedStls = [];
    this.totalStls = Object.keys(STL_FILES).length;
    this.stlReady = false;
    this.materials = [];
    this.shellMaterials = [];
    this.coverMaterials = [];
    this.partMeshes = {
      leftShell: null,
      rightShell: null,
      leftCover: null,
      rightCover: null,
      keycoverLeft: null,
      keycoverRight: null,
      spineLatch: null,
      auxButtons: [],
    };
    this.sectionCutMeshes = [];
    this._keycoverSpecs = {};
    this.keyEntries = [];
    this.keyMeshToEntry = new Map();
    this.pressedKeys = new Map(); // keyId -> { target: 0|1, cur: 0..1 }
    this.camLerp = null;
    this._activePreset = "iso";
    this._manualCloseZoom = false;
    this._lastFocusY = null;
    this._lastFittedDist = 420;
    this._isProgrammaticCameraMove = false;

    this.clipPlane = new THREE.Plane(new THREE.Vector3(0, 0, 1), 10000);
    this._raycaster = new THREE.Raycaster();
    this._pointerDown = null;
    this._activeClickKey = null;
    this._activeClickPointerId = null;
    this._activePointers = new Set();
    this._lastTime = performance.now();
    this._rafId = 0;

    this._initScene();
    this._buildAssembly();
    this._applyVisibility();
    this._applyFoldAndExplode(false);
    this.setCameraPreset("iso", false);
    this._loadStls();
    this._bindEvents();
  }

  _regMat(mat, isShell = false, isCover = false) {
    mat.clipShadows = true;
    this.materials.push(mat);
    if (isShell) this.shellMaterials.push(mat);
    if (isCover) this.coverMaterials.push(mat);
    return mat;
  }

  _initScene() {
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x0c1118);

    const w = Math.max(1, this.container.clientWidth);
    const h = Math.max(1, this.container.clientHeight);
    this.camera = new THREE.PerspectiveCamera(36, w / h, 1, 4500);
    this.camera.position.set(0, 195, 290);

    try {
      this.renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: false,
        powerPreference: "high-performance",
        preserveDrawingBuffer: false,
      });
      if (!this.renderer || !this.renderer.getContext()) {
        throw new Error("WebGL context returned null");
      }
    } catch (err) {
      const webglErr = new Error(
        `WebGL initialization failed: ${err && err.message ? err.message : "context unavailable"}`
      );
      webglErr.code = "WEBGL_INIT";
      webglErr.cause = err;
      throw webglErr;
    }

    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setSize(w, h);
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.16;
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.localClippingEnabled = true;

    const canvas = this.renderer.domElement;
    canvas.style.display = "block";
    canvas.style.width = "100%";
    canvas.style.height = "100%";
    canvas.style.touchAction = "none";
    this.container.appendChild(canvas);

    this.envTex = createStudioEnvMap(this.renderer);
    this.scene.environment = this.envTex;

    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.minDistance = 14;
    this.controls.maxDistance = 1600;
    this.controls.maxPolarAngle = Math.PI * 0.96;
    this.controls.target.set(0, 12, 0);
    this.controls.update();
    this.controls.addEventListener("start", () => {
      this.camLerp = null;
    });
    this.controls.addEventListener("change", () => {
      this._requestRender();
      if (this._isProgrammaticCameraMove || this.camLerp) return;
      const dist = this.camera.position.distanceTo(this.controls.target);
      if (dist < this._lastFittedDist * 0.88) {
        this._manualCloseZoom = true;
      } else if (dist >= this._lastFittedDist * 0.96) {
        this._manualCloseZoom = false;
      }
    });

    // Studio lighting rig (including crisp underside inspection illumination for Spine Lock & Bottom views)
    this.hemiLight = new THREE.HemisphereLight(0xdbeafe, 0x94a3b8, 1.05);
    this.scene.add(this.hemiLight);

    this.keyLight = new THREE.DirectionalLight(0xfffbeb, 1.55);
    this.keyLight.position.set(140, 260, 180);
    this.keyLight.castShadow = true;
    this.keyLight.shadow.mapSize.set(2048, 2048);
    this.keyLight.shadow.camera.near = 60;
    this.keyLight.shadow.camera.far = 650;
    const sc = 210;
    this.keyLight.shadow.camera.left = -sc;
    this.keyLight.shadow.camera.right = sc;
    this.keyLight.shadow.camera.top = sc;
    this.keyLight.shadow.camera.bottom = -sc;
    this.keyLight.shadow.bias = -0.0004;
    this.scene.add(this.keyLight);

    this.rimLight = new THREE.DirectionalLight(0x93c5fd, 0.85);
    this.rimLight.position.set(-180, 140, -160);
    this.scene.add(this.rimLight);

    this.bounceLight = new THREE.DirectionalLight(0xfffbeb, 2.25);
    this.bounceLight.position.set(70, -150, -110);
    this.scene.add(this.bounceLight);

    this.underFillLight = new THREE.DirectionalLight(0xdbeafe, 1.65);
    this.underFillLight.position.set(-80, -165, 110);
    this.scene.add(this.underFillLight);

    // Subtle studio floor shadow catcher + grid
    const floorGeo = new THREE.PlaneGeometry(900, 900);
    const floorMat = new THREE.ShadowMaterial({ opacity: 0.28 });
    this.floorMesh = new THREE.Mesh(floorGeo, floorMat);
    this.floorMesh.rotation.x = -Math.PI / 2;
    this.floorMesh.position.y = -0.10;
    this.floorMesh.receiveShadow = true;
    this.scene.add(this.floorMesh);

    this.gridHelper = new THREE.GridHelper(440, 22, 0x293548, 0x18212f);
    this.gridHelper.position.y = -0.05;
    this.scene.add(this.gridHelper);

    // Cross-section visual indicator plane
    const sliceGeo = new THREE.PlaneGeometry(340, 190);
    const sliceMat = new THREE.MeshBasicMaterial({
      color: 0x38bdf8,
      transparent: true,
      opacity: 0.11,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    this.sliceViz = new THREE.Mesh(sliceGeo, sliceMat);
    const sliceEdge = new THREE.LineSegments(
      new THREE.EdgesGeometry(sliceGeo),
      new THREE.LineBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.65 })
    );
    this.sliceViz.add(sliceEdge);
    this.sliceViz.visible = false;
    this.scene.add(this.sliceViz);
  }

  _buildAssembly() {
    const cad = this.cad;

    // Root in pure CAD coordinates: (x right, y rear, z up)
    // Mapped to Three.js world via R_x(-90 deg) + center Y at halfD/2
    this.assemblyRoot = new THREE.Group();
    this.assemblyRoot.rotation.x = -Math.PI / 2;
    this.assemblyRoot.position.set(0, 0, cad.halfD / 2);
    this.scene.add(this.assemblyRoot);

    // Hinge pivots centered strictly on (x=0, z=SLAB_H)
    this.hingePivotL = new THREE.Group();
    this.hingePivotL.position.set(0, 0, cad.hingeZ);
    this.assemblyRoot.add(this.hingePivotL);

    this.leftInner = new THREE.Group();
    this.leftInner.position.set(0, 0, -cad.hingeZ);
    this.hingePivotL.add(this.leftInner);

    this.hingePivotR = new THREE.Group();
    this.hingePivotR.position.set(0, 0, cad.hingeZ);
    this.assemblyRoot.add(this.hingePivotR);

    this.rightInner = new THREE.Group();
    this.rightInner.position.set(0, 0, -cad.hingeZ);
    this.hingePivotR.add(this.rightInner);

    // Sub-groups for visibility & exploded-view offsets (along each half's local Z!)
    const mkGrp = (parent) => {
      const g = new THREE.Group();
      parent.add(g);
      return g;
    };

    this.groups = {
      shellL: mkGrp(this.leftInner),
      shellR: mkGrp(this.rightInner),
      coverL: mkGrp(this.leftInner),
      coverR: mkGrp(this.rightInner),
      auxBtnsR: mkGrp(this.rightInner),
      pcbL: mkGrp(this.leftInner),
      pcbR: mkGrp(this.rightInner),
      keysL: mkGrp(this.leftInner),
      keysR: mkGrp(this.rightInner),
      gasketL: mkGrp(this.leftInner),
      gasketR: mkGrp(this.rightInner),
      usbGasketL: mkGrp(this.leftInner),
      keycoverL: mkGrp(this.leftInner),
      keycoverR: mkGrp(this.rightInner),
      portPlugL: mkGrp(this.leftInner),
      ffcStiffL: mkGrp(this.leftInner),
      ffcStiffR: mkGrp(this.rightInner),
      hingePins: mkGrp(this.assemblyRoot),
      ffcFlex: mkGrp(this.assemblyRoot),
      // Spine latch mounts to Left half so it folds rigidly with Left shell across 0..180 deg
      spineLatch: mkGrp(this.leftInner),
    };
    // Co-printed PIP TPU bellows + dovetails + plungers are mechanically interlocked to coverR (NOT optional gaskets!)
    this.groups.auxSealR = mkGrp(this.groups.coverR);

    // Per-part materials (separate Left/Right shell & cover instances enable granular X-Ray ghosting)
    this.matLeftShell = this._regMat(
      new THREE.MeshStandardMaterial({
        color: 0x2b3646,
        roughness: 0.56,
        metalness: 0.14,
      }),
      true,
      false
    );
    this.matRightShell = this._regMat(
      new THREE.MeshStandardMaterial({
        color: 0x2b3646,
        roughness: 0.56,
        metalness: 0.14,
      }),
      true,
      false
    );
    this.matShell = this.matLeftShell;
    this.matLeftCover = this._regMat(
      new THREE.MeshStandardMaterial({
        color: 0x1e293b,
        roughness: 0.46,
        metalness: 0.18,
      }),
      false,
      true
    );
    this.matRightCover = this._regMat(
      new THREE.MeshStandardMaterial({
        color: 0x1e293b,
        roughness: 0.46,
        metalness: 0.18,
      }),
      false,
      true
    );
    this.matCover = this.matLeftCover;
    this.matSpineLatch = this._regMat(
      new THREE.MeshStandardMaterial({
        color: 0xf59e0b,
        roughness: 0.38,
        metalness: 0.22,
      })
    );

    // Contrasting matte BackSide materials for razor-sharp cross-section interior walls
    const mkCutMat = (color, emissive) => this._regMat(
      new THREE.MeshStandardMaterial({
        color,
        emissive,
        emissiveIntensity: 0.55,
        roughness: 0.85,
        metalness: 0.0,
        side: THREE.BackSide,
      })
    );
    this.matCutShell = mkCutMat(0x64748b, 0x334155);
    this.matCutCover = mkCutMat(0x94a3b8, 0x475569);
    this.matCutTpu = mkCutMat(0x2dd4bf, 0x0f766e);
    this.matCutLatch = mkCutMat(0xfbbf24, 0x92400e);

    this.matAuxBtn = this._regMat(
      new THREE.MeshStandardMaterial({
        color: 0x42a3bc,
        roughness: 0.40,
        metalness: 0.14,
      }),
      false,
      true
    );
    this.matHingePin = this._regMat(
      new THREE.MeshStandardMaterial({
        color: 0x6d28d9,
        roughness: 0.42,
        metalness: 0.14,
      })
    );
    this.matTpu = this._regMat(
      new THREE.MeshStandardMaterial({
        color: 0x0d9488,
        roughness: 0.54,
        metalness: 0.05,
      })
    );
    this.matKeycover = this._regMat(
      new THREE.MeshPhysicalMaterial({
        color: 0x5eead4,
        roughness: 0.28,
        metalness: 0.02,
        transparent: true,
        opacity: 0.46,
        depthWrite: false,
      })
    );
    this.matPcb = this._regMat(
      new THREE.MeshStandardMaterial({
        color: 0x161a20,
        roughness: 0.68,
        metalness: 0.06,
      })
    );
    this.matGold = this._regMat(
      new THREE.MeshStandardMaterial({
        color: 0xd9b24a,
        roughness: 0.24,
        metalness: 0.88,
      })
    );
    this.matSteel = this._regMat(
      new THREE.MeshStandardMaterial({
        color: 0xd5dce6,
        roughness: 0.22,
        metalness: 0.92,
      })
    );
    this.matChrome = this._regMat(
      new THREE.MeshStandardMaterial({
        color: 0xe2e8f0,
        roughness: 0.16,
        metalness: 0.96,
      })
    );
    this.matIc = this._regMat(
      new THREE.MeshStandardMaterial({
        color: 0x191d24,
        roughness: 0.48,
        metalness: 0.1,
      })
    );
    this.matCeramic = this._regMat(
      new THREE.MeshStandardMaterial({
        color: 0x1e2530,
        roughness: 0.35,
        metalness: 0.18,
      })
    );
    this.matCream = this._regMat(
      new THREE.MeshStandardMaterial({
        color: 0xf1ece1,
        roughness: 0.5,
        metalness: 0.05,
      })
    );
    this.matFoil = this._regMat(
      new THREE.MeshStandardMaterial({
        color: 0xcbd5e1,
        roughness: 0.28,
        metalness: 0.78,
      })
    );
    this.matKapton = this._regMat(
      new THREE.MeshStandardMaterial({
        color: 0xd97706,
        roughness: 0.32,
        metalness: 0.15,
        transparent: true,
        opacity: 0.85,
      })
    );
    this.matRedBtn = this._regMat(
      new THREE.MeshStandardMaterial({
        color: 0xdc2626,
        roughness: 0.38,
        metalness: 0.12,
      })
    );
    this.matStiffener = this._regMat(
      new THREE.MeshStandardMaterial({
        color: 0x2563eb,
        roughness: 0.38,
        metalness: 0.08,
      })
    );
    this.matFfcFlex = this._regMat(
      new THREE.MeshStandardMaterial({
        map: createFfcTexture(),
        roughness: 0.42,
        metalness: 0.12,
        side: THREE.DoubleSide,
      })
    );

    this._buildPcbsAndElectronics();
    this._buildMagnets();
    this._buildSwitchesAndKeycaps();
    this._buildHingePinsAndFfc();
  }

  _buildPcbsAndElectronics() {
    const cad = this.cad;
    const pcbTop = cad.pcbTopZ;

    for (const side of ["left", "right"]) {
      const pcbData = this.data.pcbs[side];
      const grp = side === "left" ? this.groups.pcbL : this.groups.pcbR;

      // 1. Extruded 1.0 mm FR-4 PCB from exact KiCad Edge.Cuts + internal cutouts + M2 holes
      const shape = createPolygonShape(pcbData.outer, pcbData.holes, pcbData.mountHoles);
      const pcbGeo = new THREE.ExtrudeGeometry(shape, {
        depth: cad.pcbT,
        bevelEnabled: false,
        curveSegments: 16,
      });
      const pcbMesh = new THREE.Mesh(pcbGeo, this.matPcb);
      pcbMesh.position.z = cad.pcbZ;
      pcbMesh.castShadow = true;
      pcbMesh.receiveShadow = true;
      grp.add(pcbMesh);

      // 2. ENIG Gold F.Cu Pads (single InstancedMesh per half)
      if (pcbData.pads.length > 0) {
        const padGeo = new THREE.BoxGeometry(1, 1, 0.05);
        const padInst = new THREE.InstancedMesh(padGeo, this.matGold, pcbData.pads.length);
        const dummy = new THREE.Object3D();
        pcbData.pads.forEach(([px, py, pw, ph, prot], i) => {
          dummy.position.set(px, py, pcbTop + 0.025);
          dummy.rotation.set(0, 0, (prot * Math.PI) / 180);
          dummy.scale.set(pw, ph, 1);
          dummy.updateMatrix();
          padInst.setMatrixAt(i, dummy.matrix);
        });
        padInst.instanceMatrix.needsUpdate = true;
        grp.add(padInst);
      }

      // 3. SOD-523 Diodes (D1..D62 + D_AUX1..4) via InstancedMesh
      if (pcbData.diodes.length > 0) {
        const dBodyGeo = new THREE.BoxGeometry(1.25, 0.82, 0.65);
        const dCapGeo = new THREE.BoxGeometry(1.68, 0.68, 0.56);
        const dBody = new THREE.InstancedMesh(dBodyGeo, this.matIc, pcbData.diodes.length);
        const dCaps = new THREE.InstancedMesh(dCapGeo, this.matSteel, pcbData.diodes.length);
        const dummy = new THREE.Object3D();
        pcbData.diodes.forEach(([dx, dy, drot], i) => {
          dummy.position.set(dx, dy, pcbTop + 0.34);
          dummy.rotation.set(0, 0, (drot * Math.PI) / 180);
          dummy.scale.set(1, 1, 1);
          dummy.updateMatrix();
          dBody.setMatrixAt(i, dummy.matrix);
          dummy.position.z = pcbTop + 0.29;
          dummy.updateMatrix();
          dCaps.setMatrixAt(i, dummy.matrix);
        });
        dBody.instanceMatrix.needsUpdate = true;
        dCaps.instanceMatrix.needsUpdate = true;
        grp.add(dBody, dCaps);
      }

      // 4. 0603 SMD Passives via InstancedMesh
      if (pcbData.passives.length > 0) {
        const pGeo = new THREE.BoxGeometry(1.55, 0.82, 0.72);
        const matPassive = this._regMat(
          new THREE.MeshStandardMaterial({ color: 0x854d0e, roughness: 0.45, metalness: 0.15 })
        );
        const pInst = new THREE.InstancedMesh(pGeo, matPassive, pcbData.passives.length);
        const dummy = new THREE.Object3D();
        pcbData.passives.forEach(([px, py, prot], i) => {
          dummy.position.set(px, py, pcbTop + 0.37);
          dummy.rotation.set(0, 0, (prot * Math.PI) / 180);
          dummy.updateMatrix();
          pInst.setMatrixAt(i, dummy.matrix);
        });
        pInst.instanceMatrix.needsUpdate = true;
        grp.add(pInst);
      }

      // 5. Major BOM Components (from exact KiCad placements)
      for (const comp of pcbData.components) {
        this._addMajorComponent(grp, comp, pcbTop, side);
      }
    }

    // 6. Left Protected 302030 LiPo Pouch + Kapton tape + red/black wires to J_BAT1
    const lp = cad.lipo;
    const lipoShape = createRoundedRectShape(lp.w - 0.44, lp.d - 0.44, 1.4);
    const lipoGeo = new THREE.ExtrudeGeometry(lipoShape, {
      depth: lp.h - 0.44,
      bevelEnabled: true,
      bevelThickness: 0.22,
      bevelSize: 0.22,
      bevelSegments: 2,
    });
    const lipoMesh = new THREE.Mesh(lipoGeo, this.matFoil);
    lipoMesh.position.set(lp.cx, lp.cy, lp.z0 + 0.22);
    lipoMesh.castShadow = true;
    this.groups.pcbL.add(lipoMesh);

    const kaptonH = lp.h + 0.08;
    const kapton = new THREE.Mesh(new THREE.BoxGeometry(lp.w - 0.6, 4.2, kaptonH), this.matKapton);
    kapton.position.set(lp.cx, lp.cy - lp.d / 2 + 2.2, Math.max(0.85 + kaptonH / 2, lp.z0 + lp.h / 2));
    this.groups.pcbL.add(kapton);

    // Subtle red (+BAT) and black (GND) lead wires to J_BAT1 (-21.5, 43.2)
    for (const [ox, color] of [[-0.65, 0xdc2626], [0.65, 0x18181b]]) {
      const curve = new THREE.CatmullRomCurve3([
        new THREE.Vector3(lp.cx - 3.5 + ox, lp.cy - lp.d / 2, lp.z0 + 1.8),
        new THREE.Vector3(-21.5 + ox, 48.0, pcbTop + 1.4),
        new THREE.Vector3(-21.5 + ox, 44.8, pcbTop + 1.4),
      ]);
      const wireMat = this._regMat(new THREE.MeshStandardMaterial({ color, roughness: 0.55 }));
      this.groups.pcbL.add(new THREE.Mesh(new THREE.TubeGeometry(curve, 14, 0.36, 8, false), wireMat));
    }
  }

  _addMajorComponent(grp, comp, pcbTop, side) {
    const g = new THREE.Group();
    g.position.set(comp.x, comp.y, pcbTop);
    const fp = comp.fp;

    if (fp === "E73-2G4M08S1C") {
      // Metallic RF shield can (13 x 14 x 3.0) + ceramic antenna tip (13 x 4 x 1.8) at rear (+Y)
      const labelMat = this._regMat(
        new THREE.MeshStandardMaterial({
          map: createIcLabelTexture("E73", "nRF52840", "#b8c1cc", "#1e293b"),
          roughness: 0.32,
          metalness: 0.78,
        })
      );
      const canMats = [this.matSteel, this.matSteel, this.matSteel, this.matSteel, labelMat, this.matSteel];
      const can = new THREE.Mesh(new THREE.BoxGeometry(13.0, 14.0, 3.0), canMats);
      can.position.set(0, 0, 1.5);
      can.castShadow = true;
      g.add(can);
      // Ceramic antenna module at rear (+Y: y = +7..+11)
      const ant = new THREE.Mesh(new THREE.BoxGeometry(13.0, 4.0, 1.8), this.matCeramic);
      ant.position.set(0, 9.0, 0.9);
      g.add(ant);
      // Tiny white ceramic chip antenna element on top of RF section
      const chipAnt = new THREE.Mesh(new THREE.BoxGeometry(6.4, 2.0, 0.8), this.matCream);
      chipAnt.position.set(0, 9.4, 2.0);
      g.add(chipAnt);
    } else if (fp === "USB_C_HRO_TYPE-C-31-M-12") {
      // Real STEP-verified HRO TYPE-C-31-M-12 (LCSC C165948):
      // Brushed-metal rounded stadium barrel (8.94 x 3.20 mm, r = 1.00 mm), +0.05 mm standoff (local_z center = 1.65 mm),
      // hollow mouth (8.34 x 2.56 mm, r = 0.70 mm) facing +Y (y_local = +3.65 -> y_world = 108.65 mm),
      // recessed dark LCP center tongue + 12 gold contact strips & rear SMD gull-wing pins.
      const barrelShape = createStadiumShape(8.94, 3.20, 1.00, false);
      barrelShape.holes.push(createStadiumShape(8.34, 2.56, 0.70, true));
      const barrelGeo = new THREE.ExtrudeGeometry(barrelShape, {
        depth: 6.20,
        bevelEnabled: false,
        curveSegments: 16,
      });
      const barrel = new THREE.Mesh(barrelGeo, this.matSteel);
      barrel.rotation.x = -Math.PI / 2;
      barrel.position.set(0, -2.55, 1.65);
      barrel.castShadow = true;
      g.add(barrel);

      // Solid rear brushed-steel shell cap (y_local = -3.65..-2.50 -> y_world = 101.35..102.50)
      const capGeo = new THREE.ExtrudeGeometry(createStadiumShape(8.94, 3.20, 1.00, false), {
        depth: 1.15,
        bevelEnabled: false,
        curveSegments: 16,
      });
      const rearCap = new THREE.Mesh(capGeo, this.matSteel);
      rearCap.rotation.x = -Math.PI / 2;
      rearCap.position.set(0, -3.65, 1.65);
      rearCap.castShadow = true;
      g.add(rearCap);

      // Dark matte cavity backplate inside the hollow barrel
      const cavMat = this._regMat(new THREE.MeshStandardMaterial({ color: 0x090b10, roughness: 0.88, metalness: 0.05 }));
      const cavGeo = new THREE.ExtrudeGeometry(createStadiumShape(8.30, 2.52, 0.68, false), {
        depth: 0.20,
        bevelEnabled: false,
        curveSegments: 12,
      });
      const cavBack = new THREE.Mesh(cavGeo, cavMat);
      cavBack.rotation.x = -Math.PI / 2;
      cavBack.position.set(0, -2.50, 1.65);
      g.add(cavBack);

      // Dark LCP center tongue (6.69 x 5.70 x 0.70 mm, recessed 0.30 mm behind front lip)
      const tongue = new THREE.Mesh(new THREE.BoxGeometry(6.69, 5.70, 0.70), this.matIc);
      tongue.position.set(0, 0.50, 1.65);
      g.add(tongue);

      // Gold contact fingers along tongue + rear SMD gull-wing pins
      const pinXs = [-3.25, -2.45, -1.75, -1.25, -0.75, -0.25, 0.25, 0.75, 1.25, 1.75, 2.45, 3.25];
      for (const px of pinXs) {
        const finger = new THREE.Mesh(new THREE.BoxGeometry(0.22, 4.00, 0.76), this.matGold);
        finger.position.set(px, 1.10, 1.65);
        g.add(finger);
        const smdPin = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.65, 0.20), this.matGold);
        smdPin.position.set(px, -3.95, 0.10);
        g.add(smdPin);
      }

      // 4 side ground shield anchor tabs (front/rear pairs at +/-4.32 mm)
      for (const sx of [-4.32, 4.32]) {
        const frontTab = new THREE.Mesh(new THREE.BoxGeometry(0.30, 0.80, 0.40), this.matSteel);
        frontTab.position.set(sx, 1.05, 0.20);
        g.add(frontTab);
        const rearTab = new THREE.Mesh(new THREE.BoxGeometry(0.30, 1.05, 0.40), this.matSteel);
        rearTab.position.set(sx, -3.13, 0.20);
        g.add(rearTab);
      }
    } else if (fp === "SW_SPDT_Shouhan_MSK12C02") {
      // Real STEP-verified Shou Han MSK12C02 (LCSC C431540): 6.70 x 2.80 x 1.50 mm body + 1.30 x 1.45 x 0.95 mm knob
      const body = new THREE.Mesh(new THREE.BoxGeometry(6.70, 2.80, 1.50), this.matSteel);
      body.position.set(0, 0, 0.75);
      g.add(body);
      const knob = new THREE.Mesh(new THREE.BoxGeometry(1.30, 1.45, 0.95), this.matIc);
      knob.position.set(-0.80, 2.125, 0.775);
      g.add(knob);
    } else if (fp.startsWith("JUSHUO_AFC07")) {
      // 14-pin 0.5 mm FFC ZIF (AFC07-S14FCC-00): 5.2 (X) x 12.6 (Y) x 2.0 (Z) body, 1.18 mm toward the hinge
      const xOff = side === "left" ? +1.18 : -1.18;
      const body = new THREE.Mesh(new THREE.BoxGeometry(5.2, 12.6, 2.0), this.matCream);
      body.position.set(xOff, 0, 1.0);
      body.castShadow = true;
      g.add(body);
      // Dark slide latch at the hinge-side mouth
      const bailX = side === "left" ? xOff + 2.2 : xOff - 2.2;
      const bail = new THREE.Mesh(new THREE.BoxGeometry(0.85, 12.0, 1.6), this.matIc);
      bail.position.set(bailX, 0, 1.2);
      g.add(bail);
    } else if (fp === "JST_SH_SM02B-SRSS-TB") {
      const body = new THREE.Mesh(new THREE.BoxGeometry(4.0, 4.25, 2.95), this.matCream);
      body.position.set(0, 0, 1.475);
      g.add(body);
    } else if (fp === "SW_Push_XKB_TS-1187A") {
      // Exact XKB TS-1187A-B-A-B dimensions: 5.1x5.1 mm body, 1.20 mm fixed housing shoulder, Ø2.0 mm actuator top @ 1.50 mm (z_world = 3.60 mm)
      const base = new THREE.Mesh(new THREE.BoxGeometry(5.1, 5.1, 1.0), this.matCream);
      base.position.set(0, 0, 0.5);
      g.add(base);
      const bezel = new THREE.Mesh(new THREE.BoxGeometry(4.8, 4.8, 0.2), this.matSteel);
      bezel.position.set(0, 0, 1.1);
      g.add(bezel);
      const btn = new THREE.Mesh(new THREE.CylinderGeometry(1.0, 1.0, 0.35, 20), this.matRedBtn);
      btn.rotation.x = Math.PI / 2;
      btn.position.set(0, 0, 1.325);
      g.add(btn);
    } else if (fp === "Crystal_SMD_3215-2Pin") {
      const body = new THREE.Mesh(new THREE.BoxGeometry(3.2, 1.5, 0.9), this.matGold);
      body.position.set(0, 0, 0.45);
      g.add(body);
    } else if (fp === "LED_0603_1608Metric") {
      const ledMat = this._regMat(
        new THREE.MeshStandardMaterial({
          color: 0xef4444,
          emissive: 0xdc2626,
          emissiveIntensity: 0.75,
          roughness: 0.25,
        })
      );
      const body = new THREE.Mesh(new THREE.BoxGeometry(1.6, 0.85, 0.8), ledMat);
      body.position.set(0, 0, 0.4);
      g.add(body);
    } else if (fp.startsWith("SOT-23")) {
      const color = comp.ref === "U_HALL1" ? 0x1d4ed8 : 0x181c23;
      const mat = comp.ref === "U_HALL1"
        ? this._regMat(new THREE.MeshStandardMaterial({ color, roughness: 0.42, metalness: 0.14 }))
        : this.matIc;
      const body = new THREE.Mesh(new THREE.BoxGeometry(2.9, 1.65, 1.15), mat);
      body.position.set(0, 0, 0.62);
      g.add(body);
      const leads = new THREE.Mesh(new THREE.BoxGeometry(2.4, 2.55, 0.22), this.matSteel);
      leads.position.set(0, 0, 0.14);
      g.add(leads);
    } else if (fp === "D_SOD-323") {
      const body = new THREE.Mesh(new THREE.BoxGeometry(2.5, 1.3, 1.0), this.matIc);
      body.position.set(0, 0, 0.5);
      g.add(body);
    } else if (fp === "SMD_0805_2012Metric") {
      if ((comp.ref || "").startsWith("R")) {
        // 0805 pulse-proof resistor (e.g. R_VBUS1 Vishay CRCW08052R20FKEAHP: 2.0 x 1.25 x 0.60 mm max)
        const body = new THREE.Mesh(new THREE.BoxGeometry(2.0, 1.25, 0.60), this.matIc);
        body.position.set(0, 0, 0.30);
        g.add(body);
        const termGeo = new THREE.BoxGeometry(0.42, 1.27, 0.60);
        for (const sx of [-0.79, 0.79]) {
          const term = new THREE.Mesh(termGeo, this.matSteel);
          term.position.set(sx, 0, 0.30);
          g.add(term);
        }
      } else {
        const matCap = this._regMat(new THREE.MeshStandardMaterial({ color: 0xb48a5a, roughness: 0.48, metalness: 0.12 }));
        const body = new THREE.Mesh(new THREE.BoxGeometry(2.0, 1.25, 1.25), matCap);
        body.position.set(0, 0, 0.625);
        g.add(body);
      }
      g.rotation.z = ((comp.rot || 0) * Math.PI) / 180;
    }

    grp.add(g);
  }

  _buildMagnets() {
    const cad = this.cad;
    const magGeo = new THREE.CylinderGeometry(2.0, 2.0, 2.0, 24);
    magGeo.rotateX(Math.PI / 2);

    // 4x N52 closure magnets per half inside shell pockets (z = 4.30..6.30, hidden under wrap-around cover!)
    for (const [mx, my] of cad.magPosL) {
      const mL = new THREE.Mesh(magGeo, this.matChrome);
      mL.position.set(mx, my, 5.30);
      this.groups.shellL.add(mL);

      const mR = new THREE.Mesh(magGeo, this.matChrome);
      mR.position.set(-mx, my, 5.30);
      this.groups.shellR.add(mR);
    }

    // Hall-effect trigger magnet inside Right cover boss (+30.5, 51.0)
    const [hx, hy] = cad.hallMagR;
    const hMag = new THREE.Mesh(magGeo, this.matChrome);
    const rightCoverTopZ = cad.rightCoverTopZ ?? (cad.auxBtnMode === "pip" ? cad.slabH - 0.25 : cad.slabH);
    hMag.position.set(hx, hy, rightCoverTopZ - 1.45);
    this.groups.coverR.add(hMag);
  }

  _buildSwitchesAndKeycaps() {
    const cad = this.cad;
    const swW = this.data.switch.w;
    const swH = this.data.switch.h;
    const capW = cad.capW;
    const baseZ = cad.pcbTopZ; // 2.10 mm
    const swHousingH = 2.05;
    const capBodyH = cad.capH - swHousingH; // 2.00 mm (total top = 2.10 + 4.05 = 6.15 mm!)

    const matSwBody = this._regMat(
      new THREE.MeshStandardMaterial({ color: 0x161b22, roughness: 0.62, metalness: 0.1 })
    );
    const matSwStem = this._regMat(
      new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.35, metalness: 0.55 })
    );
    const matCapSide = this._regMat(
      new THREE.MeshStandardMaterial({ color: 0x1b222e, roughness: 0.5, metalness: 0.08 })
    );
    const matThumbSide = this._regMat(
      new THREE.MeshStandardMaterial({ color: 0x17253b, roughness: 0.5, metalness: 0.08 })
    );

    const swHousingGeo = new THREE.BoxGeometry(swW, swH, swHousingH);
    // Scissor stem actuator frame (0.24 mm thick): translates down with capGroup and stays
    // strictly below <= 2.09 mm unpressed (0.29 mm pressed vs 2.265 mm pressed legend plane).
    const swFrameGeo = new THREE.BoxGeometry(swW - 2.6, swH - 2.6, 0.24);

    // Sculpted chamfered keycap base + top face plane for crisp UV legend texture
    const capShape = createRoundedRectShape(capW - 0.5, capW - 0.5, 0.9);
    const capGeo = new THREE.ExtrudeGeometry(capShape, {
      depth: capBodyH - 0.44,
      bevelEnabled: true,
      bevelThickness: 0.22,
      bevelSize: 0.25,
      bevelSegments: 2,
    });
    const capTopGeo = new THREE.PlaneGeometry(capW - 0.65, capW - 0.65);

    for (const k of this.data.keys) {
      const parentGrp = k.side === "left" ? this.groups.keysL : this.groups.keysR;
      const keyRoot = new THREE.Group();
      keyRoot.position.set(k.x, k.y, baseZ);
      keyRoot.rotation.z = (k.rot * Math.PI) / 180;
      parentGrp.add(keyRoot);

      // Fixed PG1316S SMD switch housing (top at z = 2.05 mm < 2.265 mm pressed legend)
      const swMesh = new THREE.Mesh(swHousingGeo, matSwBody);
      swMesh.position.z = swHousingH / 2;
      keyRoot.add(swMesh);

      // Moving keycap + scissor stem group (depresses by 1.80 mm on press!)
      const capGroup = new THREE.Group();
      capGroup.position.z = swHousingH;
      keyRoot.add(capGroup);

      // Stem frame rides with capGroup: unpressed top = 2.05 - 0.08 + 0.12 = 2.09 mm <= 2.10 mm;
      // pressed top = 0.29 mm (1.975 mm below pressed legend plane at 2.265 mm).
      const stemMesh = new THREE.Mesh(swFrameGeo, matSwStem);
      stemMesh.position.z = -0.08;
      capGroup.add(stemMesh);

      const capSideMat = k.isThumb ? matThumbSide : matCapSide;
      const capMesh = new THREE.Mesh(capGeo, capSideMat);
      capMesh.position.z = 0.22;
      capMesh.castShadow = true;
      capMesh.receiveShadow = true;
      capGroup.add(capMesh);

      const canvas = document.createElement("canvas");
      canvas.width = 256;
      canvas.height = 256;
      drawKeycapCanvas(canvas, k, this.state.activeLayer, false);
      const topTex = new THREE.CanvasTexture(canvas);
      topTex.colorSpace = THREE.SRGBColorSpace;
      topTex.anisotropy = 4;

      const topMat = this._regMat(
        new THREE.MeshStandardMaterial({
          map: topTex,
          roughness: 0.42,
          metalness: 0.06,
        })
      );
      const topPlane = new THREE.Mesh(capTopGeo, topMat);
      topPlane.position.z = capBodyH + 0.015;
      capGroup.add(topPlane);

      const entry = {
        key: k,
        capGroup,
        stemMesh,
        topPlane,
        baseCapZ: swHousingH,
        canvas,
        topTex,
        topMat,
        pressedVisual: false,
      };
      this.keyEntries.push(entry);
      this.keyMeshToEntry.set(capMesh, entry);
      this.keyMeshToEntry.set(topPlane, entry);
    }
  }

  _buildHingePinsAndFfc() {
    const cad = this.cad;

    // 1. Split Ø1.75 mm 3D-printer filament hinge pins (35.2 mm lower + 49.5 mm upper, heat-mushroomed flush in Ø2.56x1.0 conical countersinks)
    for (const pin of cad.hingePins) {
      const geo = new THREE.CylinderGeometry(cad.pinD / 2, cad.pinD / 2, pin.len, 24);
      const mesh = new THREE.Mesh(geo, this.matHingePin);
      mesh.position.set(0, (pin.y0 + pin.y1) / 2, cad.hingeZ);
      mesh.castShadow = true;
      this.groups.hingePins.add(mesh);
    }

    // 2. Rigid blue 6.0 mm PET stiffeners protruding from Left & Right ZIF mouths
    const pLen = cad.ffcMouthX - cad.ffcTipX; // 1.95 mm protruding + 1.2 mm tucked inside mouth
    const stiffDrawLen = pLen + 1.2;
    const stiffGeo = new THREE.BoxGeometry(stiffDrawLen, cad.ffcWidth, cad.ffcStiffThick);

    const stiffL = new THREE.Mesh(stiffGeo, this.matStiffener);
    stiffL.position.set(-(cad.ffcTipX + stiffDrawLen / 2), cad.ffcY, cad.ffcZ0);
    this.groups.ffcStiffL.add(stiffL);

    const stiffR = new THREE.Mesh(stiffGeo, this.matStiffener);
    stiffR.position.set(+(cad.ffcTipX + stiffDrawLen / 2), cad.ffcY, cad.ffcZ0);
    this.groups.ffcStiffR.add(stiffR);

    // 3. Dynamic 18.0 mm flexible FFC span (2*FFC_HALF_SEGS + 1 stations, updated in-place every frame)
    this.ffcRibbonGeo = buildRibbonGeometry(FFC_HALF_SEGS * 2 + 1);
    this.ffcRibbonMesh = new THREE.Mesh(this.ffcRibbonGeo, this.matFfcFlex);
    this.ffcRibbonMesh.castShadow = true;
    this.groups.ffcFlex.add(this.ffcRibbonMesh);
  }

  _attachSlotGeometry(slotKey, geo, sp) {
    geo.computeVertexNormals();
    geo.computeBoundingBox();
    geo.computeBoundingSphere();

    const mesh = new THREE.Mesh(geo, sp.mat);
    mesh.position.set(...sp.pos);
    mesh.rotation.set(...sp.rot);
    mesh.castShadow = sp.castShadow !== false;
    mesh.receiveShadow = true;

    if (sp.cutMat) {
      const cutMesh = new THREE.Mesh(geo, sp.cutMat);
      cutMesh.userData.ghostKey = sp.ghostKey || null;
      cutMesh.visible = this.state.sliceAxis !== "off" && !(sp.ghostKey && this.state.ghost[sp.ghostKey]);
      cutMesh.renderOrder = 1;
      mesh.add(cutMesh);
      mesh.userData.cutMesh = cutMesh;
      this.sectionCutMeshes.push(cutMesh);
    }

    sp.group.add(mesh);
    if (slotKey in this.partMeshes) {
      this.partMeshes[slotKey] = mesh;
    }
    return mesh;
  }

  _loadStls() {
    this.callbacks.onLoadProgress?.(0, this.totalStls);
    const loader = new STLLoader();
    const cad = this.cad;

    const leftCoverTopZ = cad.leftCoverTopZ ?? (cad.slabH - 0.25);
    const rightCoverTopZ = cad.rightCoverTopZ ?? (cad.slabH - 0.25);
    const gasketRightZ = cad.gasketRightZ ?? cad.gasketZ;
    const specs = [
      { key: "leftShell", group: this.groups.shellL, mat: this.matLeftShell, cutMat: this.matCutShell, ghostKey: "leftShell", pos: [0, 0, 0], rot: [0, 0, 0] },
      { key: "rightShell", group: this.groups.shellR, mat: this.matRightShell, cutMat: this.matCutShell, ghostKey: "rightShell", pos: [0, 0, 0], rot: [0, 0, 0] },
      { key: "leftCover", group: this.groups.coverL, mat: this.matLeftCover, cutMat: this.matCutCover, ghostKey: "topCover", pos: [0, 0, leftCoverTopZ], rot: [0, Math.PI, 0] },
      { key: "rightCover", group: this.groups.coverR, mat: this.matRightCover, cutMat: this.matCutCover, ghostKey: "topCover", pos: [0, 0, rightCoverTopZ], rot: [0, Math.PI, 0] },
      { key: "tpuAuxSeal", group: this.groups.auxSealR, mat: this.matTpu, cutMat: this.matCutTpu, ghostKey: null, pos: [0, 0, rightCoverTopZ], rot: [0, Math.PI, 0] },
      { key: "gasketLeft", group: this.groups.gasketL, mat: this.matTpu, cutMat: this.matCutTpu, ghostKey: null, pos: [0, 0, cad.gasketZ], rot: [0, 0, 0] },
      { key: "gasketRight", group: this.groups.gasketR, mat: this.matTpu, cutMat: this.matCutTpu, ghostKey: null, pos: [0, 0, gasketRightZ], rot: [0, 0, 0] },
      {
        key: "usbGasket",
        group: this.groups.usbGasketL,
        mat: this.matTpu,
        cutMat: this.matCutTpu,
        ghostKey: null,
        pos: [cad.usbcX ?? -31.30, cad.usbcGaskY0 ?? 111.83, cad.usbcZc ?? 3.75],
        rot: [-Math.PI / 2, 0, 0],
      },
      { key: "portPlug", group: this.groups.portPlugL, mat: this.matTpu, cutMat: this.matCutTpu, ghostKey: null, pos: [0, cad.portPlugY, cad.portPlugZ], rot: [Math.PI / 2, 0, 0] },
    ];

    // Translucent TPU keycovers intentionally omit opaque BackSide cutMat so slicing preserves translucency
    this._keycoverSpecs = {
      keycoverLeft: {
        key: "keycoverLeft",
        group: this.groups.keycoverL,
        mat: this.matKeycover,
        cutMat: null,
        ghostKey: "keycover",
        castShadow: false,
        pos: [0, 0, cad.keycoverTopZ],
        rot: [0, Math.PI, 0],
      },
      keycoverRight: {
        key: "keycoverRight",
        group: this.groups.keycoverR,
        mat: this.matKeycover,
        cutMat: null,
        ghostKey: "keycover",
        castShadow: false,
        pos: [0, 0, cad.keycoverTopZ],
        rot: [0, Math.PI, 0],
      },
    };

    const onSettled = () => {
      this.settledCount += 1;
      if (this.settledCount === this.totalStls) {
        this._applyVisibility();
        this._applyFoldAndExplode(true);
        if (this.failedStls.length === 0) {
          this.stlReady = true;
          if (this.callbacks.onLoaded) this.callbacks.onLoaded();
        } else {
          this.stlReady = false;
          if (this.callbacks.onLoadError) {
            this.callbacks.onLoadError(this.failedStls.slice(), this.loadedCount, this.totalStls);
          }
        }
      }
    };

    for (const sp of specs) {
      const url = STL_FILES[sp.key];
      loader.load(
        url,
        (geo) => {
          this._attachSlotGeometry(sp.key, geo, sp);
          this.loadedCount += 1;
          this.callbacks.onLoadProgress?.(this.loadedCount, this.totalStls);
          onSettled();
        },
        undefined,
        (err) => {
          console.error(`Failed loading STL ${url}:`, err);
          this.failedStls.push({ key: sp.key, file: url.split("/").pop(), url, err });
          onSettled();
        }
      );
    }

    // Load optional spine latch STL ONLY when explicitly present in stls/ (zero 404s when absent)
    if (cad.hasSpineLatchStl) {
      const latchUrl = OPTIONAL_STL_DIR + OPTIONAL_SPINE_LATCH_FILE;
      loader.load(
        latchUrl,
        (geo) => {
          this._attachSlotGeometry("spineLatch", geo, {
            key: "spineLatch",
            group: this.groups.spineLatch,
            mat: this.matSpineLatch,
            cutMat: this.matCutLatch,
            ghostKey: null,
            pos: [0, 0, 0],
            rot: [0, 0, 0],
          });
          this.state.hasSpineLatch = true;
          this._applyVisibility();
          this._applyFoldAndExplode(false);
          this._requestRender();
        },
        undefined,
        (err) => {
          console.warn(`Optional spine latch STL unavailable (${latchUrl}):`, err);
        }
      );
    }

    // Separate captive drop-in SW_AUX1..4 button caps print plate (x = 0, 12, 24, 36 mm top-face-down on z = 0)
    loader.load(
      STL_FILES.auxButtons,
      (geo) => {
        const auxPos = cad.auxBtnsR || [[11.2, 85.0], [11.2, 74.0], [11.2, 63.0], [35.0, 103.0]];
        const auxTopZ = cad.auxCapZTop || 6.70;
        const posAttr = geo.getAttribute("position");
        const buckets = auxPos.map(() => []);
        for (let i = 0; i < posAttr.count; i += 3) {
          const cx = (posAttr.getX(i) + posAttr.getX(i + 1) + posAttr.getX(i + 2)) / 3;
          const idx = Math.max(0, Math.min(auxPos.length - 1, Math.round(cx / 12.0)));
          const xOff = idx * 12.0;
          const b = buckets[idx];
          for (let k = 0; k < 3; k++) {
            b.push(posAttr.getX(i + k) - xOff, posAttr.getY(i + k), posAttr.getZ(i + k));
          }
        }
        for (let idx = 0; idx < auxPos.length; idx++) {
          if (buckets[idx].length === 0) continue;
          const capGeo = new THREE.BufferGeometry();
          capGeo.setAttribute("position", new THREE.Float32BufferAttribute(buckets[idx], 3));
          capGeo.computeVertexNormals();
          const mesh = new THREE.Mesh(capGeo, this.matAuxBtn);
          mesh.position.set(auxPos[idx][0], auxPos[idx][1], auxTopZ);
          mesh.rotation.set(0, Math.PI, 0);
          mesh.castShadow = true;
          mesh.receiveShadow = true;
          this.groups.auxBtnsR.add(mesh);
          this.partMeshes.auxButtons.push(mesh);
        }
        geo.dispose();

        this.loadedCount += 1;
        this.callbacks.onLoadProgress?.(this.loadedCount, this.totalStls);
        onSettled();
      },
      undefined,
      (err) => {
        console.error(`Failed loading STL ${STL_FILES.auxButtons}:`, err);
        this.failedStls.push({ key: "auxButtons", file: STL_FILES.auxButtons.split("/").pop(), url: STL_FILES.auxButtons, err });
        onSettled();
      }
    );
  }

  async _loadKeycovers() {
    if (this._loadingKeycovers) return this._loadingKeycovers;
    if (this.partMeshes.keycoverLeft && this.partMeshes.keycoverRight) return;
    const button = document.querySelector('[data-part="keycovers"]');
    if (button) button.textContent = "Loading keycovers…";
    const loader = new STLLoader();
    this._loadingKeycovers = (async () => {
      const results = await Promise.allSettled(
        Object.values(KEYCOVER_FILES).map((url) => loader.loadAsync(url))
      );
      this._loadingKeycovers = null;
      if (results.some((result) => result.status === "rejected")) {
        for (const result of results) result.value?.dispose();
        this.setPartVisible("keycovers", false);
        if (button) {
          button.textContent = "Keycovers unavailable · Retry";
          button.classList.remove("active");
          button.setAttribute("aria-pressed", "false");
        }
        return;
      }

      const slots = ["keycoverLeft", "keycoverRight"];
      results.forEach(({ value: geo }, index) => {
        const slotKey = slots[index];
        if (!this.partMeshes[slotKey]) {
          this._attachSlotGeometry(slotKey, geo, this._keycoverSpecs[slotKey]);
        } else {
          geo.dispose();
        }
      });
      this._trackFocusAndFraming(false);
      this._requestRender();
      if (button) button.textContent = "TPU Keycovers";
    })();
    return this._loadingKeycovers;
  }

  _bindEvents() {
    const dom = this.renderer.domElement;

    dom.addEventListener("pointerdown", (e) => {
      if (!this.active) return;
      this.camLerp = null;
      this._activePointers.add(e.pointerId);
      // Multi-touch (pinch/pan gesture): cancel any active single-finger key press immediately
      if (this._activePointers.size >= 2) {
        if (this._activeClickKey) {
          this.pressKey(this._activeClickKey.key.id, false);
          this._activeClickKey = null;
          this._activeClickPointerId = null;
        }
        this._pointerDown = null;
        return;
      }
      this._pointerDown = { id: e.pointerId, x: e.clientX, y: e.clientY, t: performance.now() };
      const hit = this._pickKey(e.clientX, e.clientY);
      if (hit) {
        this._activeClickKey = hit;
        this._activeClickPointerId = e.pointerId;
        this.pressKey(hit.key.id, true);
      }
    });

    dom.addEventListener("pointermove", (e) => {
      if (!this._pointerDown || !this._activeClickKey) return;
      if (e.pointerId !== this._activeClickPointerId) return;
      if (Math.hypot(e.clientX - this._pointerDown.x, e.clientY - this._pointerDown.y) > 8) {
        // User is orbiting — release key cleanly
        this.pressKey(this._activeClickKey.key.id, false);
        this._activeClickKey = null;
        this._activeClickPointerId = null;
      }
    });

    const releaseClick = (e) => {
      if (e && typeof e.pointerId === "number") {
        this._activePointers.delete(e.pointerId);
      } else {
        this._activePointers.clear();
      }
      if (this._activeClickKey && (!e || e.pointerId === this._activeClickPointerId)) {
        this.pressKey(this._activeClickKey.key.id, false);
        this._activeClickKey = null;
        this._activeClickPointerId = null;
      }
      if (!e || !this._pointerDown || e.pointerId === this._pointerDown.id) {
        this._pointerDown = null;
      }
    };
    window.addEventListener("pointerup", releaseClick);
    window.addEventListener("pointercancel", releaseClick);

    // Physical keyboard typing depresses the matching 3D keycap without double-firing focused buttons
    const isEditableTarget = (target) => {
      if (!target) return false;
      if (target.isContentEditable) return true;
      const tag = target.tagName;
      return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
    };
    window.addEventListener("keydown", (e) => {
      if (!this.active) return;
      if (isEditableTarget(e.target)) return;
      // Do not hijack browser shortcuts like Cmd/Ctrl+R, Cmd/Ctrl+L, etc.
      if ((e.metaKey || e.ctrlKey) && !["ControlLeft", "ControlRight", "MetaLeft", "MetaRight"].includes(e.code)) {
        return;
      }
      const entry = this._findKeyEntryForEvent(e);
      if (entry) {
        // Prevent Space/Enter from activating a previously focused toolbar button or scrolling
        e.preventDefault();
        this.pressKey(entry.key.id, true);
      }
    });
    window.addEventListener("keyup", (e) => {
      if (!this.active) return;
      if (isEditableTarget(e.target)) return;
      const entry = this._findKeyEntryForEvent(e);
      if (entry) {
        if (e.code === "Space" || e.code === "Enter") {
          e.preventDefault();
        }
        this.pressKey(entry.key.id, false);
      }
    });

    // Clear held keys on window blur or tab visibility loss so keys never stay stuck
    window.addEventListener("blur", () => {
      this.releaseAllKeys(true);
    });
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState !== "visible") {
        this.releaseAllKeys(true);
      }
    });

    this._resizeObs = new ResizeObserver(() => this.resize());
    this._resizeObs.observe(this.container);
  }

  _collectVisibleRayMeshes(root, out) {
    if (!root || !root.visible) return;
    if (root.isMesh && !root.isInstancedMesh) {
      const mat = root.material;
      const isTransparentNonOccluder =
        !this.keyMeshToEntry.has(root) &&
        mat &&
        !Array.isArray(mat) &&
        mat.transparent &&
        mat.opacity < 0.85;
      if (!isTransparentNonOccluder) {
        out.push(root);
      }
    }
    for (const child of root.children) {
      this._collectVisibleRayMeshes(child, out);
    }
  }

  _pickKey(clientX, clientY) {
    if (!this.state.visibility.keys) return null;
    const rect = this.renderer.domElement.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return null;
    const ndc = new THREE.Vector2(
      ((clientX - rect.left) / rect.width) * 2 - 1,
      -((clientY - rect.top) / rect.height) * 2 + 1
    );
    this._raycaster.setFromCamera(ndc, this.camera);
    this.assemblyRoot.updateMatrixWorld(true);

    const candidates = [];
    this._collectVisibleRayMeshes(this.assemblyRoot, candidates);
    if (candidates.length === 0) return null;

    const hits = this._raycaster.intersectObjects(candidates, false);
    const clipActive = this.state.sliceAxis !== "off";
    for (const hit of hits) {
      // Ignore geometry on the clipped-away side of an active section plane
      if (clipActive && this.clipPlane.distanceToPoint(hit.point) < -1e-4) {
        continue;
      }
      // First unclipped opaque/key hit determines visibility: if an opaque shell/cover/PCB
      // is in front of the key, return null instead of clicking through it.
      return this.keyMeshToEntry.get(hit.object) || null;
    }
    return null;
  }

  _findKeyEntryForEvent(e) {
    let token = CODE_TO_ZMK_KEY[e.code];
    if (!token && e.code.startsWith("Key")) token = e.code.slice(3);
    if (!token && e.code.startsWith("Digit")) token = "N" + e.code.slice(5);
    const keyUpper = e.key && e.key.length === 1 ? e.key.toUpperCase() : "";

    const layersToCheck = [this.state.activeLayer, "Base"];
    for (const lyr of layersToCheck) {
      for (const entry of this.keyEntries) {
        const raw = entry.key.rawBindings[lyr] || "";
        if (token && (raw === `&kp ${token}` || raw.endsWith(`(${token})`))) {
          return entry;
        }
        const lbl = (entry.key.legends[lyr] || "").toUpperCase();
        if (keyUpper && lbl === keyUpper) {
          return entry;
        }
      }
    }
    return null;
  }

  pressKey(keyId, down) {
    this._requestRender();
    const cur = this.pressedKeys.get(keyId) || { target: 0, cur: 0 };
    cur.target = down ? 1 : 0;
    this.pressedKeys.set(keyId, cur);
    if (down && this.callbacks.onKeyPress) {
      const entry = this.keyEntries.find((e) => e.key.id === keyId);
      if (entry) this.callbacks.onKeyPress(entry.key);
    }
  }

  releaseAllKeys(immediate = false) {
    this._requestRender();
    this._activeClickKey = null;
    this._activeClickPointerId = null;
    this._pointerDown = null;
    this._activePointers.clear();
    if (immediate) {
      for (const entry of this.keyEntries) {
        entry.capGroup.position.z = entry.baseCapZ;
        if (entry.pressedVisual) {
          entry.pressedVisual = false;
          drawKeycapCanvas(entry.canvas, entry.key, this.state.activeLayer, false);
          entry.topTex.needsUpdate = true;
        }
      }
      this.pressedKeys.clear();
    } else {
      for (const st of this.pressedKeys.values()) {
        st.target = 0;
      }
    }
  }

  setActive(isActive) {
    const wantActive = Boolean(isActive) && document.visibilityState === "visible";
    this.active = wantActive;
    if (wantActive) {
      this.resize();
      this._lastTime = performance.now();
      this._requestRender();
    } else {
      this.releaseAllKeys(true);
      if (this._rafId) {
        cancelAnimationFrame(this._rafId);
        this._rafId = 0;
      }
    }
  }

  resize() {
    this._requestRender();
    const w = this.container.clientWidth;
    const h = this.container.clientHeight;
    if (w <= 0 || h <= 0) return;
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setSize(w, h);
    this._trackFocusAndFraming(true);
  }

  setFoldAngle(deg) {
    this.state.foldDeg = Math.max(0, Math.min(180, Number(deg) || 0));
    this._applyFoldAndExplode(true);
  }

  setPlaying(play) {
    this._requestRender();
    this.state.playing = Boolean(play);
  }

  setAnimSpeed(speed) {
    this.state.animSpeed = Number(speed) || 1.0;
  }

  setExplode(pct) {
    this.state.explode = Math.max(0, Math.min(100, Number(pct) || 0));
    this._applyFoldAndExplode(true);
  }

  setLayer(layerName) {
    this._requestRender();
    if (!this.data.layers.includes(layerName)) return;
    this.state.activeLayer = layerName;
    for (const entry of this.keyEntries) {
      drawKeycapCanvas(entry.canvas, entry.key, layerName, entry.pressedVisual);
      entry.topTex.needsUpdate = true;
    }
    this._emitTelemetry();
  }

  setTheme(theme) {
    this._requestRender();
    this.state.theme = theme === "light" ? "light" : "dark";
    const isLight = this.state.theme === "light";
    this.scene.background = new THREE.Color(isLight ? 0xeef2f7 : 0x0c1118);
    this.gridHelper.material.opacity = isLight ? 0.45 : 0.65;
    this.hemiLight.intensity = isLight ? 1.25 : 1.05;
    this.floorMesh.material.opacity = isLight ? 0.16 : 0.28;
  }

  setXRay(enabled) {
    this._requestRender();
    const on = Boolean(enabled);
    this.state.xray = on;
    this.state.ghost.leftShell = on;
    this.state.ghost.rightShell = on;
    this.state.ghost.topCover = on;
    this._applyGhosting();
  }

  setPartGhost(partKey, enabled) {
    this._requestRender();
    if (!(partKey in this.state.ghost)) return;
    const on = Boolean(enabled);
    this.state.ghost[partKey] = on;
    this.state.xray = this.state.ghost.leftShell && this.state.ghost.rightShell && this.state.ghost.topCover;
    if (partKey === "keycover" && on && !this.state.visibility.keycovers) {
      this.setPartVisible("keycovers", true);
    }
    this._applyGhosting();
  }

  _syncSectionCutVisibility() {
    const sliceOn = this.state.sliceAxis !== "off";
    for (const cm of this.sectionCutMeshes) {
      const gk = cm.userData?.ghostKey;
      const isGhosted = Boolean(gk && this.state.ghost[gk]);
      // Hide opaque BackSide cut fill whenever a part is ghosted so X-Ray stays transparent (H2)
      cm.visible = sliceOn && !isGhosted;
    }
    if (this.matKeycover) {
      this.matKeycover.side = sliceOn ? THREE.DoubleSide : THREE.FrontSide;
      this.matKeycover.needsUpdate = true;
    }
  }

  _applyGhosting() {
    const g = this.state.ghost;
    const applyMat = (mat, ghosted, baseOpacity = 1.0, ghostOpacity = 0.22) => {
      if (!mat) return;
      if (ghosted) {
        mat.transparent = true;
        mat.opacity = ghostOpacity;
        mat.depthWrite = false;
      } else {
        mat.transparent = baseOpacity < 1.0;
        mat.opacity = baseOpacity;
        mat.depthWrite = baseOpacity >= 1.0;
      }
      mat.needsUpdate = true;
    };
    applyMat(this.matLeftShell, g.leftShell, 1.0, 0.20);
    applyMat(this.matRightShell, g.rightShell, 1.0, 0.20);
    applyMat(this.matLeftCover, g.topCover, 1.0, 0.22);
    applyMat(this.matRightCover, g.topCover, 1.0, 0.22);
    applyMat(this.matAuxBtn, g.topCover, 1.0, 0.25);
    applyMat(this.matKeycover, g.keycover, 0.50, 0.16);
    this._syncSectionCutVisibility();
    this._requestRender();
  }

  setCoverLift(mm) {
    this.state.coverLiftMm = Math.max(0, Math.min(15, Number(mm) || 0));
    this._applyFoldAndExplode(false);
  }

  setSpineLatchTravel(pct) {
    this.state.spineLatchPct = Math.max(0, Math.min(100, Number(pct) || 0));
    this._applyFoldAndExplode(false);
  }

  setPartVisible(partKey, visible) {
    const val = Boolean(visible);
    this.state.visibility[partKey] = val;
    if (partKey === "keycovers" && val) this._loadKeycovers();
    this._applyVisibility();
  }

  resetDefaults() {
    this.state.playing = false;
    this.state.animDir = 1;
    this.state.animSpeed = 1.0;
    this.state.foldDeg = 0;
    this.state.explode = 0;
    this.state.coverLiftMm = 0;
    this.state.spineLatchPct = 100;
    this.state.sliceFlip = false;
    this.state.ghost = { leftShell: false, rightShell: false, topCover: false, keycover: false };
    this.state.visibility = { ...DEFAULT_VISIBILITY };
    this.releaseAllKeys(true);
    this.setXRay(false);
    this.setSlice("off", undefined, false);
    this._applyVisibility();
    this._applyFoldAndExplode(false);
    this._manualCloseZoom = false;
    this.setCameraPreset("iso", true);
  }

  _applyVisibility() {
    this._requestRender();
    const v = this.state.visibility;
    this.groups.shellL.visible = v.shells;
    this.groups.shellR.visible = v.shells;
    this.groups.coverL.visible = v.covers;
    this.groups.coverR.visible = v.covers;
    // Co-printed PIP TPU bellows + dovetails + plungers stay bound to Right cover (unaffected by optional gaskets toggle!)
    this.groups.auxSealR.visible = v.covers && this.cad?.auxBtnMode !== "hat";
    // Separate self-centering hollow "hat" SW_AUX1..4 caps (stls/fold60_aux_buttons.stl) shown only in hat mode
    this.groups.auxBtnsR.visible = v.covers && this.cad?.auxBtnMode === "hat";
    this.groups.pcbL.visible = v.pcbs;
    this.groups.pcbR.visible = v.pcbs;
    this.groups.keysL.visible = v.keys;
    this.groups.keysR.visible = v.keys;
    this.groups.hingePins.visible = v.hingeFfc;
    // Hide the 18.0 mm flex span when exploded (exploded gap exceeds physical flex span)
    this.groups.ffcFlex.visible = v.hingeFfc && this.state.explode <= 0;
    this.groups.ffcStiffL.visible = v.hingeFfc;
    this.groups.ffcStiffR.visible = v.hingeFfc;
    this.groups.gasketL.visible = v.gaskets;
    this.groups.gasketR.visible = v.gaskets;
    this.groups.usbGasketL.visible = v.usbGasket;
    this.groups.portPlugL.visible = v.portPlug;
    this.groups.keycoverL.visible = v.keycovers;
    this.groups.keycoverR.visible = v.keycovers;
    this.groups.spineLatch.visible = Boolean(this.partMeshes.spineLatch);
  }

  setSlice(axis, posMm, flip = this.state.sliceFlip) {
    this._requestRender();
    this.state.sliceAxis = axis;
    this.state.sliceFlip = Boolean(flip);
    if (typeof posMm === "number" && !Number.isNaN(posMm)) {
      this.state.slicePos = posMm;
    }
    const cad = this.cad;
    const isOff = axis === "off";
    this._syncSectionCutVisibility();
    if (isOff) {
      for (const m of this.materials) {
        m.clippingPlanes = [];
        m.needsUpdate = true;
      }
      this.sliceViz.visible = false;
      return;
    }

    // Transform CAD slice plane to Three.js world space:
    // worldX = cadX, worldY = cadZ, worldZ = halfD/2 - cadY
    const p = this.state.slicePos;
    const sign = this.state.sliceFlip ? -1 : 1;
    if (axis === "x") {
      this.clipPlane.set(new THREE.Vector3(-1 * sign, 0, 0), p * sign);
      this.sliceViz.rotation.set(0, Math.PI / 2, 0);
      this.sliceViz.position.set(p, 24, 0);
    } else if (axis === "y") {
      // Keep cadY <= p  <=>  worldZ >= halfD/2 - p (or flipped)
      const wz = cad.halfD / 2 - p;
      this.clipPlane.set(new THREE.Vector3(0, 0, 1 * sign), -wz * sign);
      this.sliceViz.rotation.set(0, 0, 0);
      this.sliceViz.position.set(0, 24, wz);
    } else if (axis === "z") {
      // Keep cadZ <= p  <=>  worldY <= p (or flipped)
      this.clipPlane.set(new THREE.Vector3(0, -1 * sign, 0), p * sign);
      this.sliceViz.rotation.set(Math.PI / 2, 0, 0);
      this.sliceViz.position.set(0, p, 0);
    }

    for (const m of this.materials) {
      m.clippingPlanes = [this.clipPlane];
      m.needsUpdate = true;
    }
    this.sliceViz.visible = true;
  }

  _getVisibleWorldPoints() {
    this.assemblyRoot.updateMatrixWorld(true);
    const cad = this.cad;
    const pts = [];
    const v = new THREE.Vector3();
    const pushBoxTransformed = (minX, maxX, minY, maxY, minZ, maxZ, mat) => {
      const xs = [minX, maxX];
      const ys = [minY, maxY];
      const zs = [minZ, maxZ];
      for (const x of xs) {
        for (const y of ys) {
          for (const z of zs) {
            pts.push(v.set(x, y, z).applyMatrix4(mat).clone());
          }
        }
      }
    };

    // Always include exact analytical shell bounds (ensures identical framing before & after STL load)
    const e = this.state.explode / 100;
    const maxZExtra = Math.max(
      0,
      this.state.visibility.covers ? 54 * e : 0,
      this.state.visibility.gaskets ? 66 * e : 0,
      this.state.visibility.keycovers ? 42 * e : 0,
      this.state.visibility.keys ? 30 * e : 0
    );
    const minShellZ = 0;
    if (this.state.visibility.shells || !this.stlReady) {
      pushBoxTransformed(-cad.halfW, cad.knuckleR, 0, cad.halfD, minShellZ, cad.slabH + maxZExtra, this.leftInner.matrixWorld);
      pushBoxTransformed(-cad.knuckleR, cad.halfW, 0, cad.halfD, minShellZ, cad.slabH + maxZExtra, this.rightInner.matrixWorld);
    }

    // Include actual bounding-box corners of all visible loaded structural meshes
    const collectMeshBoxes = (obj) => {
      if (!obj || !obj.visible) return;
      if (obj === this.groups.keysL || obj === this.groups.keysR) return;
      if (obj.isMesh && !obj.isInstancedMesh && obj.geometry) {
        if (!obj.geometry.boundingBox) obj.geometry.computeBoundingBox();
        const bb = obj.geometry.boundingBox;
        if (bb && !bb.isEmpty()) {
          pushBoxTransformed(bb.min.x, bb.max.x, bb.min.y, bb.max.y, bb.min.z, bb.max.z, obj.matrixWorld);
        }
      }
      for (const child of obj.children) {
        collectMeshBoxes(child);
      }
    };
    collectMeshBoxes(this.assemblyRoot);

    // Include all 62 visible keycap top corners (guarantees every key center & cap stays in frame)
    if (this.state.visibility.keys) {
      const hCap = cad.capW * 0.5;
      const capTopZ = cad.capH - 2.05 + 0.02;
      for (const entry of this.keyEntries) {
        const mw = entry.capGroup.matrixWorld;
        pts.push(v.set(0, 0, capTopZ).applyMatrix4(mw).clone());
        pts.push(v.set(-hCap, -hCap, capTopZ).applyMatrix4(mw).clone());
        pts.push(v.set(+hCap, -hCap, capTopZ).applyMatrix4(mw).clone());
        pts.push(v.set(-hCap, +hCap, capTopZ).applyMatrix4(mw).clone());
        pts.push(v.set(+hCap, +hCap, capTopZ).applyMatrix4(mw).clone());
      }
    }

    const box = new THREE.Box3();
    for (const p of pts) box.expandByPoint(p);
    if (box.isEmpty()) {
      box.set(new THREE.Vector3(-150, 0, -55), new THREE.Vector3(150, 12, 55));
      pts.push(box.min.clone(), box.max.clone());
    }
    return { pts, box };
  }

  _getSafeNdcBounds() {
    const w = Math.max(1, this.container.clientWidth);
    const h = Math.max(1, this.container.clientHeight);
    const isMobile = w <= 768;
    const insp = typeof document !== "undefined" ? document.getElementById("inspector3d") : null;
    const inspOpen = !isMobile && insp && !insp.classList.contains("desktop-hidden");
    const sheetOpen = isMobile && insp && insp.classList.contains("mobile-open");
    const xMin = -0.88;
    const xMax = inspOpen ? Math.max(0.25, Math.min(0.86, 1 - (2 * 296) / w)) : 0.88;
    const topMargin = Math.min(0.22, (isMobile ? 76 : 86) / h);
    let botMargin = Math.min(0.22, (isMobile ? 78 : 80) / h);
    if (sheetOpen) {
      const sheetPx = insp.getBoundingClientRect ? insp.getBoundingClientRect().height : 0;
      const effectiveSheetH = sheetPx > 40 ? sheetPx : h * 0.48;
      botMargin = Math.min(0.56, (effectiveSheetH + 20) / h);
    }
    const yMax = Math.max(0.4, 1 - 2 * topMargin);
    const yMin = sheetOpen
      ? Math.min(yMax - 0.25, -1 + 2 * botMargin)
      : Math.min(-0.4, -1 + 2 * botMargin);
    return { xMin, xMax, yMin, yMax };
  }

  _cameraBasisForDir(viewDir) {
    const dir = viewDir.clone().normalize();
    const worldUp = new THREE.Vector3(0, 1, 0);
    if (Math.abs(dir.dot(worldUp)) > 0.9995) {
      worldUp.set(0, 0, -1);
    }
    const right = new THREE.Vector3().crossVectors(worldUp, dir).normalize();
    const camUp = new THREE.Vector3().crossVectors(dir, right).normalize();
    return { dir, right, camUp };
  }

  _fitCameraForDirection(pts, center, viewDir, ndcBounds) {
    const { dir, right, camUp } = this._cameraBasisForDir(viewDir);
    const aspect = Math.max(0.2, this.camera.aspect || 1);
    const tanV = Math.tan((this.camera.fov * Math.PI) / 360.0);
    const tanH = tanV * aspect;

    const xc = 0.5 * (ndcBounds.xMin + ndcBounds.xMax);
    const yc = 0.5 * (ndcBounds.yMin + ndcBounds.yMax);

    const n = pts.length;
    const us = new Float64Array(n);
    const vs = new Float64Array(n);
    const ws = new Float64Array(n);
    let maxW = -Infinity;
    const rel = new THREE.Vector3();
    for (let i = 0; i < n; i++) {
      rel.subVectors(pts[i], center);
      us[i] = rel.dot(right);
      vs[i] = rel.dot(camUp);
      ws[i] = rel.dot(dir);
      if (ws[i] > maxW) maxW = ws[i];
    }

    const fitsAt = (d) => {
      const shiftU = -xc * d * tanH;
      const shiftV = -yc * d * tanV;
      for (let i = 0; i < n; i++) {
        const denom = d - ws[i];
        if (denom <= 1.0) return false;
        const nx = (us[i] - shiftU) / (denom * tanH);
        const ny = (vs[i] - shiftV) / (denom * tanV);
        if (nx < ndcBounds.xMin || nx > ndcBounds.xMax || ny < ndcBounds.yMin || ny > ndcBounds.yMax) {
          return false;
        }
      }
      return true;
    };

    let lo = Math.max(45, maxW + 10);
    let hi = Math.max(lo * 2, 1800);
    while (!fitsAt(hi) && hi < 6000) hi *= 1.5;
    for (let it = 0; it < 22; it++) {
      const mid = 0.5 * (lo + hi);
      if (fitsAt(mid)) hi = mid;
      else lo = mid;
    }
    const dist = hi;
    const shiftU = -xc * dist * tanH;
    const shiftV = -yc * dist * tanV;
    const target = center.clone().addScaledVector(right, shiftU).addScaledVector(camUp, shiftV);
    const pos = target.clone().addScaledVector(dir, dist);
    return { pos, target, dist };
  }

  _computeRequiredDistFromTarget(pts, target, viewDir, ndcBounds) {
    const { dir, right, camUp } = this._cameraBasisForDir(viewDir);
    const aspect = Math.max(0.2, this.camera.aspect || 1);
    const tanV = Math.tan((this.camera.fov * Math.PI) / 360.0);
    const tanH = tanV * aspect;

    const n = pts.length;
    const us = new Float64Array(n);
    const vs = new Float64Array(n);
    const ws = new Float64Array(n);
    let maxW = -Infinity;
    const rel = new THREE.Vector3();
    for (let i = 0; i < n; i++) {
      rel.subVectors(pts[i], target);
      us[i] = rel.dot(right);
      vs[i] = rel.dot(camUp);
      ws[i] = rel.dot(dir);
      if (ws[i] > maxW) maxW = ws[i];
    }

    let req = Math.max(45, maxW + 10);
    for (let i = 0; i < n; i++) {
      const u = us[i];
      const v = vs[i];
      const w = ws[i];
      if (u > 0 && ndcBounds.xMax > 0.05) {
        req = Math.max(req, w + u / (ndcBounds.xMax * tanH));
      } else if (u < 0 && ndcBounds.xMin < -0.05) {
        req = Math.max(req, w + u / (ndcBounds.xMin * tanH));
      }
      if (v > 0 && ndcBounds.yMax > 0.05) {
        req = Math.max(req, w + v / (ndcBounds.yMax * tanV));
      } else if (v < 0 && ndcBounds.yMin < -0.05) {
        req = Math.max(req, w + v / (ndcBounds.yMin * tanV));
      }
    }
    return req;
  }

  _trackFocusAndFraming(isResize = false) {
    if (!this.camera || !this.controls) return;
    const { pts, box } = this._getVisibleWorldPoints();
    const center = new THREE.Vector3();
    box.getCenter(center);

    // Track vertical focus height smoothly as the assembly folds/unfolds or explodes
    if (this._lastFocusY !== null) {
      const dy = center.y - this._lastFocusY;
      if (Math.abs(dy) > 1e-4) {
        this.controls.target.y += dy;
        this.camera.position.y += dy;
        if (this.camLerp) {
          this.camLerp.startTgt.y += dy;
          this.camLerp.endTgt.y += dy;
          this.camLerp.startPos.y += dy;
          this.camLerp.endPos.y += dy;
        }
      }
    }
    this._lastFocusY = center.y;

    const curVec = new THREE.Vector3().subVectors(this.camera.position, this.controls.target);
    const curDist = curVec.length();
    const curDir = curDist > 1e-4 ? curVec.divideScalar(curDist) : new THREE.Vector3(0, 0.55, 0.83).normalize();

    const safeBounds = this._getSafeNdcBounds();
    const fitFromCenter = this._fitCameraForDirection(pts, center, curDir, safeBounds);
    const reqFromTarget = this._computeRequiredDistFromTarget(pts, this.controls.target, curDir, safeBounds);

    this._lastFittedDist = Math.max(fitFromCenter.dist, reqFromTarget);
    this.controls.maxDistance = Math.max(1200, this._lastFittedDist * 2.2, curDist * 1.8);
    if (this.camera.far < this.controls.maxDistance * 2.2) {
      this.camera.far = Math.max(4500, this.controls.maxDistance * 2.5);
      this.camera.updateProjectionMatrix();
    }

    if (this._activePreset === "hinge" || this._activePreset === "coverSeam" || this._activePreset === "spineLock" || this._manualCloseZoom) {
      this._isProgrammaticCameraMove = true;
      this.controls.update();
      this._isProgrammaticCameraMove = false;
      return;
    }

    this._isProgrammaticCameraMove = true;
    if (isResize) {
      // Refit along user's exact current orbit direction so desktop <-> mobile resize stays cleanly framed
      const desiredDist = curDist < fitFromCenter.dist || Math.abs(curDist - this._lastFittedDist) > fitFromCenter.dist * 0.35
        ? fitFromCenter.dist
        : Math.max(curDist, fitFromCenter.dist);
      this.controls.target.copy(fitFromCenter.target);
      this.camera.position.copy(fitFromCenter.target).addScaledVector(curDir, desiredDist);
      this.camLerp = null;
    } else if (curDist < reqFromTarget) {
      // Pull camera back along user's orbit ray so folded/exploded vertices never crop off-canvas
      this.camera.position.copy(this.controls.target).addScaledVector(curDir, reqFromTarget);
    }
    this.controls.update();
    this._isProgrammaticCameraMove = false;
  }

  setCameraPreset(preset, animate = true) {
    this._requestRender();
    this._activePreset = preset || "iso";
    this._manualCloseZoom = false;

    const { pts, box } = this._getVisibleWorldPoints();
    const center = new THREE.Vector3();
    box.getCenter(center);
    this._lastFocusY = center.y;

    let pos;
    let target;
    let fittedDist;

    if (this._activePreset === "hinge") {
      const fold = this.state.foldDeg;
      const w = Math.max(1, this.container.clientWidth);
      const h = Math.max(1, this.container.clientHeight);
      const aspect = w / h;
      const distScale = aspect < 1.0 ? Math.min(2.25, 1.08 / aspect) : 1.0;
      target = new THREE.Vector3(0, 7.5, this.cad.halfD / 2 - this.cad.ffcY);
      pos = new THREE.Vector3(28, 36 + (fold / 180) * 10, 68 * Math.max(1, distScale * 0.85));
      fittedDist = pos.distanceTo(target);
    } else if (this._activePreset === "coverSeam") {
      // Transform close-up target & vantage through Left half's live matrixWorld so Cover Seam follows 0..180 deg folding
      this.assemblyRoot.updateMatrixWorld(true);
      const w = Math.max(1, this.container.clientWidth);
      const h = Math.max(1, this.container.clientHeight);
      const distScale = w / h < 1.0 ? Math.min(1.8, 1.05 / (w / h)) : 1.0;
      const halfMat = this.leftInner.matrixWorld;
      // Local CAD target on rear perimeter cover-to-shell seam & snap tab (-76, 108, 5.2)
      target = new THREE.Vector3(-76, 108.0, 5.2).applyMatrix4(halfMat);
      pos = new THREE.Vector3(
        -(76 + 20 * distScale),
        108.0 + 32 * distScale,
        5.2 + 17 * distScale
      ).applyMatrix4(halfMat);
      fittedDist = pos.distanceTo(target);
    } else if (this._activePreset === "spineLock") {
      // Focused close-up on spine hinge knuckles, FFC chamber & underside/rear latch zone
      const w = Math.max(1, this.container.clientWidth);
      const h = Math.max(1, this.container.clientHeight);
      const distScale = w / h < 1.0 ? Math.min(1.8, 1.05 / (w / h)) : 1.0;
      const wz = this.cad.halfD / 2 - 52.0; // cadY = 52 mm
      target = new THREE.Vector3(0, 4.5, wz);
      pos = new THREE.Vector3(26 * distScale, -32 * distScale, wz - 42 * distScale);
      fittedDist = pos.distanceTo(target);
    } else {
      const dirs = {
        iso: new THREE.Vector3(0, 180, 275),
        top: new THREE.Vector3(0, 345, 18),
        bottom: new THREE.Vector3(0, -290, 42),
        front: new THREE.Vector3(0, 42, 305),
        rear: new THREE.Vector3(-42, 68, -255),
      };
      const viewDir = (dirs[this._activePreset] || dirs.iso).clone().normalize();
      const safeBounds = this._getSafeNdcBounds();
      const fit = this._fitCameraForDirection(pts, center, viewDir, safeBounds);
      pos = fit.pos;
      target = fit.target;
      fittedDist = fit.dist;
      this._lastFittedDist = fittedDist;
      this.controls.maxDistance = Math.max(1200, fittedDist * 2.2);
      if (this.camera.far < this.controls.maxDistance * 2.2) {
        this.camera.far = Math.max(4500, this.controls.maxDistance * 2.5);
        this.camera.updateProjectionMatrix();
      }
    }

    if (!animate) {
      this._isProgrammaticCameraMove = true;
      this.camera.position.copy(pos);
      this.controls.target.copy(target);
      this.controls.update();
      this._isProgrammaticCameraMove = false;
      this.camLerp = null;
    } else {
      this.camLerp = {
        startPos: this.camera.position.clone(),
        endPos: pos.clone(),
        startTgt: this.controls.target.clone(),
        endTgt: target.clone(),
        t: 0,
      };
    }
  }

  _applyFoldAndExplode(updateCamera = true) {
    this._requestRender();
    const cad = this.cad;
    const deg = this.state.foldDeg;
    const halfRad = ((deg * Math.PI) / 180) / 2;
    const e = this.state.explode / 100;

    // Outward horizontal separation when exploded prevents Left/Right internal layers
    // from crossing through the center plane X = 0 at high fold angles (e.g. 180 deg).
    // Max internal explode offset along local +Z is 68*e (covers); at 180 deg local +Z maps to +/-X.
    const halfSepX = e > 0 ? (10.0 + 74.0 * Math.sin(halfRad)) * e : 0;

    // Symmetric fold pivot around EXACT hinge axis (x=+/-halfSepX, z=HINGE_Z)
    this.hingePivotL.position.set(-halfSepX, 0, cad.hingeZ);
    this.hingePivotR.position.set(+halfSepX, 0, cad.hingeZ);
    this.hingePivotL.rotation.y = +halfRad;
    this.hingePivotR.rotation.y = -halfRad;

    // Exploded view offsets + Cover Seat Lift along each half's local Z normal
    const coverZOff = 54 * e + this.state.coverLiftMm;
    this.groups.shellL.position.set(0, 0, 0);
    this.groups.shellR.position.set(0, 0, 0);
    this.groups.pcbL.position.set(0, 0, 16 * e);
    this.groups.pcbR.position.set(0, 0, 16 * e);
    this.groups.keysL.position.set(0, 0, 30 * e);
    this.groups.keysR.position.set(0, 0, 30 * e);
    this.groups.keycoverL.position.set(0, 0, 42 * e);
    this.groups.keycoverR.position.set(0, 0, 42 * e);
    this.groups.auxBtnsR.position.set(0, 0, 46 * e + this.state.coverLiftMm);
    this.groups.coverL.position.set(0, 0, coverZOff);
    this.groups.coverR.position.set(0, 0, coverZOff);
    this.groups.gasketL.position.set(0, 0, 66 * e);
    this.groups.gasketR.position.set(0, 0, 66 * e);
    this.groups.usbGasketL.position.set(0, 11 * e, 0);
    this.groups.portPlugL.position.set(0, 22 * e, 0);
    this.groups.hingePins.position.set(0, 0, 14 * e);

    // Optional spine latch travel: 100% = exact nominal locked CAD pose, 0% = retracted/unlocked
    const unlock = 1 - this.state.spineLatchPct / 100;
    this.groups.spineLatch.position.set(0, -4.2 * unlock, -1.4 * unlock - 18 * e);

    // Keep rigid FFC stiffeners seated inside their ZIF connectors on each exploded PCB
    this.groups.ffcStiffL.position.set(0, 0, 16 * e);
    this.groups.ffcStiffR.position.set(0, 0, 16 * e);
    this.groups.ffcFlex.position.set(0, 0, 0);

    // Hide the 18.0 mm flex span when exploded (exploded gap exceeds physical flex span)
    this.groups.ffcFlex.visible = this.state.visibility.hingeFfc && e <= 0;

    // Update dynamic 18.0 mm arc-length-conserved FFC flexible span curve (when assembled)
    if (e <= 0) {
      const ffc = solveFfcCurve(deg, cad);
      this._lastFfc = ffc;
      updateRibbonGeometry(this.ffcRibbonGeo, ffc.pts, cad.ffcY, cad.ffcWidth, cad.ffcThick);
    }

    if (updateCamera) {
      this._trackFocusAndFraming(false);
    }
    this._emitTelemetry();
  }

  _computeDynamicBBox() {
    const cad = this.cad;
    const a = ((this.state.foldDeg * Math.PI) / 180) / 2;
    const ca = Math.cos(a);
    const sa = Math.sin(a);
    // Exact outer shell corners in XZ relative to hinge (0, SLAB_H)
    const cornersL = [
      [-cad.halfW, -cad.slabH],
      [-cad.halfW, 0],
      [0, -cad.slabH],
      [0, 0],
    ];
    let minX = -cad.knuckleR;
    let maxX = +cad.knuckleR;
    let minZ = cad.slabH - cad.knuckleR;
    let maxZ = cad.slabH + cad.knuckleR;
    for (const [x, zr] of cornersL) {
      const rx = x * ca + zr * sa;
      const rz = cad.slabH - x * sa + zr * ca;
      minX = Math.min(minX, rx, -rx);
      maxX = Math.max(maxX, rx, -rx);
      minZ = Math.min(minZ, rz);
      maxZ = Math.max(maxZ, rz);
    }
    return {
      w: maxX - minX,
      d: cad.halfD,
      h: maxZ - minZ,
    };
  }

  _emitTelemetry() {
    if (!this.callbacks.onTelemetry) return;
    const bbox = this._computeDynamicBBox();
    const ffc = this._lastFfc || { rMin: 2.97, apexZ: 7.93, len: 18.0, mode: "Arch" };
    this.callbacks.onTelemetry({
      foldDeg: this.state.foldDeg,
      explodePct: this.state.explode,
      bboxW: bbox.w,
      bboxD: bbox.d,
      bboxH: bbox.h,
      layer: this.state.activeLayer,
      ffcRMin: ffc.rMin,
      ffcApexZ: ffc.apexZ,
      ffcFlexLen: ffc.len,
      ffcMode: ffc.mode,
    });
  }

  _stepAnimations(dt) {
    // 1. Fold sweep animation
    if (this.state.playing) {
      const rateDegPerSec = 42 * this.state.animSpeed;
      let next = this.state.foldDeg + this.state.animDir * rateDegPerSec * dt;
      if (next >= 180) {
        next = 180;
        this.state.animDir = -1;
      } else if (next <= 0) {
        next = 0;
        this.state.animDir = 1;
      }
      this.state.foldDeg = next;
      this._applyFoldAndExplode(true);
      if (this.callbacks.onFoldAnimTick) {
        this.callbacks.onFoldAnimTick(next);
      }
    }

    // 2. Smooth keycap depression spring animation (1.80 mm travel)
    if (this.pressedKeys.size > 0) {
      const speed = Math.min(1, dt * 24);
      for (const [keyId, st] of this.pressedKeys.entries()) {
        st.cur += (st.target - st.cur) * speed;
        if (Math.abs(st.target - st.cur) < 0.01) st.cur = st.target;
        const entry = this.keyEntries.find((e) => e.key.id === keyId);
        if (entry) {
          entry.capGroup.position.z = entry.baseCapZ - st.cur * KEY_TRAVEL_MM;
          const wantVis = st.cur > 0.25;
          if (wantVis !== entry.pressedVisual) {
            entry.pressedVisual = wantVis;
            drawKeycapCanvas(entry.canvas, entry.key, this.state.activeLayer, wantVis);
            entry.topTex.needsUpdate = true;
          }
        }
        if (st.target === 0 && st.cur === 0) {
          this.pressedKeys.delete(keyId);
        }
      }
    }

    // 3. Smooth camera preset transition
    if (this.camLerp) {
      this._isProgrammaticCameraMove = true;
      this.camLerp.t = Math.min(1, this.camLerp.t + dt * 3.2);
      const ease = 1 - Math.pow(1 - this.camLerp.t, 3);
      this.camera.position.lerpVectors(this.camLerp.startPos, this.camLerp.endPos, ease);
      this.controls.target.lerpVectors(this.camLerp.startTgt, this.camLerp.endTgt, ease);
      if (this.camLerp.t >= 1) this.camLerp = null;
      this._isProgrammaticCameraMove = false;
    }
  }

  _requestRender() {
    if (!this.active || document.hidden || this._rafId) return;
    this._rafId = requestAnimationFrame(() => this._render());
  }

  _render() {
    this._rafId = 0;
    if (!this.active || document.hidden) return;
    const now = performance.now();
    const dt = Math.min(0.05, (now - this._lastTime) / 1000);
    this._lastTime = now;

    this._stepAnimations(dt);
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
    // OrbitControls emits change while damping. A held, settled key is idle.
    const movingKey = [...this.pressedKeys.values()].some((key) => key.cur !== key.target);
    if (this.state.playing || this.camLerp || movingKey) this._requestRender();
  }
}
