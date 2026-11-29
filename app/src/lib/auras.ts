// Auras (content/auras/auras.yaml): effects drawn around a companion, in sprite pixels so
// they match the art. Each kind is a function from the time to the pixels behind and in
// front of the companion; a new kind is a drawer here plus AURA_KINDS in
// lightlings/core/auras.py.

// Room around the sprite an aura can draw into, in sprite pixels
export const AURA_PAD = 16;
// Where a still aura (picker cards, Reduce Motion) is frozen
export const STILL_MS = 1200;

// Sprite pixels, so negative or past the edge is fine (up to AURA_PAD). Colors are
// "#RRGGBBAA"; keep the number of different ones small - each is one path.
export type AuraPixel = { x: number; y: number; color: string; w?: number; h?: number };
export type AuraFrame = { back: AuraPixel[]; front: AuraPixel[] };

// The sprite's drawn area (its resting frame), in sprite pixels, and its head: most
// companions face sideways, so effects that belong over the head use headX / headTop
export type AuraGeometry = {
  left: number;
  right: number;
  top: number;
  bottom: number;
  cx: number;
  mid: number;
  headX: number;
  headTop: number;
};

type Drawer = (t: number, g: AuraGeometry, colors: string[]) => AuraFrame;

type RGBA = [number, number, number, number];

function parse(hex: string): RGBA {
  return [
    parseInt(hex.slice(1, 3), 16),
    parseInt(hex.slice(3, 5), 16),
    parseInt(hex.slice(5, 7), 16),
    hex.length >= 9 ? parseInt(hex.slice(7, 9), 16) : 255,
  ];
}

function toHex(c: RGBA): string {
  return `#${c.map((v) => Math.round(Math.min(255, Math.max(0, v))).toString(16).padStart(2, '0')).join('').toUpperCase()}`;
}

function mix(a: RGBA, b: RGBA, k: number): RGBA {
  return [0, 1, 2, 3].map((i) => a[i] + (b[i] - a[i]) * k) as RGBA;
}

function tri(x: number) {
  return Math.max(0, 1 - Math.abs(x));
}

// Rounded to a few steps, so a fading effect stays a handful of paths
function steps(k: number, n = 6) {
  return Math.round(Math.min(1, Math.max(0, k)) * n) / n;
}

function withAlpha(c: RGBA, k: number): string {
  return toHex([c[0], c[1], c[2], c[3] * steps(k, 8)]);
}

function px(list: AuraPixel[], x: number, y: number, color: string, w?: number, h?: number) {
  list.push({ x: Math.round(x), y: Math.round(y), color, w, h });
}

// colors: [ring shadow, ring highlight]
const halo: Drawer = (t, g, colors) => {
  const dark = parse(colors[0] ?? '#C98A1EFF');
  const light = parse(colors[1] ?? '#FFF4C8FF');
  const front: AuraPixel[] = [];
  const y0 = g.headTop - 6;
  const spin = t / 900;
  const dots = 28;
  for (let i = 0; i < dots; i++) {
    const a = (i / dots) * Math.PI * 2;
    const ahead = ((((a - spin) % (Math.PI * 2)) + Math.PI * 2) % (Math.PI * 2)) - Math.PI;
    const bright = steps(tri(ahead / 1.1));
    px(front, g.headX + Math.cos(a) * 10, y0 + Math.sin(a) * 2.6, toHex(mix(dark, light, 0.35 + bright * 0.65)));
  }
  for (const [dx, dy, offset] of [[-14, 2, 0], [13, -1, 900], [-6, -4, 1700]]) {
    const k = tri((((t + offset) % 2400) / 300) - 1);
    if (k <= 0) continue;
    const c = withAlpha(light, k);
    px(front, g.headX + dx, y0 + dy, c);
    if (k > 0.5) {
      px(front, g.headX + dx - 1, y0 + dy, c);
      px(front, g.headX + dx + 1, y0 + dy, c);
      px(front, g.headX + dx, y0 + dy - 1, c);
      px(front, g.headX + dx, y0 + dy + 1, c);
    }
  }
  return { back: [], front };
};

// Keep in sync with AURA_KINDS in lightlings/core/auras.py
export const AURA_KINDS: Record<string, Drawer> = { halo };

export function auraGeometry(rows: string[], head?: [number, number] | null): AuraGeometry {
  let left = Infinity;
  let right = -1;
  let top = Infinity;
  let bottom = -1;
  rows.forEach((row, y) => {
    for (let x = 0; x < row.length; x++) {
      if (row[x] === '.') continue;
      left = Math.min(left, x);
      right = Math.max(right, x);
      top = Math.min(top, y);
      bottom = Math.max(bottom, y);
    }
  });
  if (right < 0) return { left: 0, right: 0, top: 0, bottom: 0, cx: 0, mid: 0, headX: 0, headTop: 0 };
  const cx = (left + right) / 2;
  return {
    left,
    right,
    top,
    bottom,
    cx,
    mid: (top + bottom) / 2,
    headX: head?.[0] ?? cx,
    headTop: head?.[1] ?? top,
  };
}
