// Auras (content/auras/auras.yaml): effects drawn around a companion, in sprite pixels so
// they match the art. Each kind is a function from the time to the pixels behind and in
// front of the companion; a new kind is a drawer here plus AURA_KINDS in
// lightlings/core/auras.py.

import { INDEX_CHARS } from '@/components/pixel-sprite';

// Room around the sprite an aura can draw into, in sprite pixels
export const AURA_PAD = 16;
// Where a still aura (picker cards, Reduce Motion) is frozen
export const STILL_MS = 1200;

// Sprite pixels, so negative or past the edge is fine (up to AURA_PAD). Colors are
// "#RRGGBBAA"; keep the number of different ones small - each is one path.
export type AuraPixel = { x: number; y: number; color: string; w?: number; h?: number };
export type AuraFrame = { back: AuraPixel[]; front: AuraPixel[] };

// The sprite's drawn area (its resting frame), in sprite pixels, and its head: most
// companions face sideways, so effects that belong over the head use headX / headTop.
// The body fields leave out translucent pixels (the ground shadow).
export type AuraGeometry = {
  left: number;
  right: number;
  top: number;
  bottom: number;
  cx: number;
  mid: number;
  headX: number;
  headTop: number;
  // Lowest solid row, where it stands
  feet: number;
  // 1 = facing right (its head is right of its middle), -1 = left
  facing: 1 | -1;
  // Solid pixels next to a see-through one
  edge: [number, number][];
  // The edge pixels with nothing solid above them (the tops of its head, back...)
  tops: [number, number][];
  // The solid body as one rect per horizontal run
  runs: { x: number; y: number; w: number }[];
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

// A stable 0..1 from any numbers, so the same moment always draws the same frame
function rand(...n: number[]) {
  let h = 2166136261;
  for (const v of n) h = Math.imul(h ^ Math.floor(v * 1000), 16777619);
  h ^= h >>> 13;
  h = Math.imul(h, 2246822507);
  h ^= h >>> 16;
  return (h >>> 0) / 4294967296;
}

function pick<T>(list: T[], r: number): T {
  return list[Math.floor(r * list.length) % list.length];
}

// A repeating effect: which time round it is (each placed anew) and how far through
function loop(t: number, period: number, offset: number) {
  const at = t + offset;
  return { round: Math.floor(at / period), p: (at % period) / period };
}

const halfW = (g: AuraGeometry) => (g.right - g.left) / 2;
const halfH = (g: AuraGeometry) => (g.feet - g.top) / 2;
const bodyMid = (g: AuraGeometry) => (g.top + g.feet) / 2;
const CROSS = [[-1, 0], [1, 0], [0, -1], [0, 1]];

// colors: [star, glint]
const twinkle: Drawer = (t, g, colors) => {
  const star = parse(colors[0] ?? '#FFE9A8FF');
  const glint = parse(colors[1] ?? '#FFFFFFFF');
  const front: AuraPixel[] = [];
  for (let i = 0; i < 10; i++) {
    const { round, p } = loop(t, 1500 + i * 170, rand(i, 1) * 3000);
    const k = tri(p * 2.6 - 1);
    if (k <= 0) continue;
    const a = rand(i, round, 2) * Math.PI * 2;
    const reach = 0.8 + rand(i, round, 3) * 0.5;
    const x = g.cx + Math.cos(a) * (halfW(g) + 4) * reach;
    const y = Math.min(g.feet - 2, bodyMid(g) + Math.sin(a) * (halfH(g) + 4) * reach);
    px(front, x, y, withAlpha(glint, 0.4 + k * 0.6));
    if (k < 0.25) continue;
    const arm = withAlpha(star, k);
    for (const [dx, dy] of CROSS) px(front, x + dx, y + dy, arm);
    if (k < 0.6) continue;
    const tip = withAlpha(star, k * 0.55);
    for (const [dx, dy] of CROSS) px(front, x + dx * 2, y + dy * 2, tip);
    // The biggest ones get a third ring of points
    if (i % 3 || k < 0.85) continue;
    for (const [dx, dy] of CROSS) px(front, x + dx * 3, y + dy * 3, withAlpha(star, 0.3));
  }
  return { back: [], front };
};

// colors: [glow, core]
const fireflies: Drawer = (t, g, colors) => {
  const glow = parse(colors[0] ?? '#B8F25AFF');
  const core = parse(colors[1] ?? '#F8FFD0FF');
  const back: AuraPixel[] = [];
  const front: AuraPixel[] = [];
  for (let i = 0; i < 8; i++) {
    const orbit = t / (5200 + i * 900) + rand(i, 1) * 7;
    const x = g.cx + Math.sin(orbit) * (halfW(g) + 6) + Math.sin(t / 700 + i * 3) * 1.5;
    const drift = Math.sin(t / (3900 + i * 650) + rand(i, 2) * 7) * halfH(g) * 0.85;
    const y = Math.min(g.feet - 2, bodyMid(g) + drift + Math.cos(t / 520 + i) * 1.2);
    // On the far side of its loop it flies behind the companion
    const layer = Math.cos(orbit) < 0 ? back : front;
    const pulse = 0.5 + 0.5 * Math.sin(t / 380 + i * 2.1);
    // A 2x2 body in a soft glow that swells as it pulses
    px(layer, x, y, withAlpha(core, 0.6 + pulse * 0.4), 2, 2);
    const halo = withAlpha(glow, 0.35 + pulse * 0.55);
    for (const [dx, dy] of [[-1, 0], [-1, 1], [2, 0], [2, 1], [0, -1], [1, -1], [0, 2], [1, 2]]) {
      px(layer, x + dx, y + dy, halo);
    }
    if (pulse < 0.6) continue;
    const outer = withAlpha(glow, (pulse - 0.5) * 0.6);
    for (const [dx, dy] of [[-2, 0], [-2, 1], [3, 0], [3, 1], [0, -2], [1, -2], [0, 3], [1, 3]]) {
      px(layer, x + dx, y + dy, outer);
    }
  }
  return { back, front };
};

// colors: [petal, petal shade]
const petals: Drawer = (t, g, colors) => {
  const petal = parse(colors[0] ?? '#FFB8D2FF');
  const shade = parse(colors[1] ?? '#E57AA3FF');
  const back: AuraPixel[] = [];
  const front: AuraPixel[] = [];
  // A tumbling petal turning through four poses: p = petal, s = its shaded side
  const poses = [
    ['pp.', '.ps'],
    ['.p', 'ps', 's.'],
    ['.pp', 'ss.'],
    ['p.', 'ps', '.s'],
  ];
  for (let i = 0; i < 11; i++) {
    const { round, p } = loop(t, 4300 + i * 470, rand(i, 1) * 6000);
    const k = Math.min(1, p / 0.1, (1 - p) / 0.15);
    const sway = Math.sin(p * Math.PI * 3 + i) * 4;
    const x = g.left - 6 + rand(i, round, 2) * (g.right - g.left + 12) + sway;
    const y = g.top - 10 + p * (g.feet - g.top + 11);
    const layer = i % 3 === 0 ? back : front;
    const pose = poses[(Math.floor(t / 300) + i) % poses.length];
    const tone = { p: withAlpha(petal, k), s: withAlpha(shade, k) };
    pose.forEach((row, dy) => {
      for (let dx = 0; dx < row.length; dx++) {
        const c = row[dx];
        if (c === 'p' || c === 's') px(layer, x + dx, y + dy, tone[c]);
      }
    });
  }
  return { back, front };
};

// colors: [arc, core]
const arcCrackle: Drawer = (t, g, colors) => {
  const arc = parse(colors[0] ?? '#6CCBFFFF');
  const core = parse(colors[1] ?? '#F0FAFFFF');
  const front: AuraPixel[] = [];
  // Only from where a bolt would leap sideways or up, never into the ground
  const edge = g.edge.filter(([x, y]) => y - bodyMid(g) < Math.abs(x - g.cx) * 0.6);
  if (!edge.length) return { back: [], front };
  // Re-jagged every few frames, so a bolt crackles while it's lit
  const jag = Math.floor(t / 70);
  // Offsets put a bolt on screen at STILL_MS, so the still card shows one
  for (const [i, offset] of [[0, 0], [1, 280], [2, 560], [3, 830]]) {
    const { round, p } = loop(t, 1100, offset);
    if (p > 0.22) continue;
    const fade = p > 0.15 ? 0.5 : 1;
    const [sx, sy] = pick(edge, rand(i, round, 1));
    const len = Math.hypot(sx - g.cx, sy - bodyMid(g)) || 1;
    const dx = (sx - g.cx) / len;
    const dy = (sy - bodyMid(g)) / len;
    const glow = withAlpha(arc, fade * 0.55);
    let x = sx;
    let y = sy;
    const steps = 9 + Math.floor(rand(i, round, 2) * 5);
    const forkAt = 3 + Math.floor(rand(i, round, 3) * 4);
    for (let s = 1; s <= steps; s++) {
      const kink = (rand(i, jag, s) - 0.5) * 2.6;
      x += dx - dy * kink;
      y += dy + dx * kink;
      // A bright trunk with arc-colored glow on both sides, thinning toward the tip
      px(front, x, y, withAlpha(s < steps - 2 ? core : arc, fade));
      if (s < steps - 3) {
        px(front, x - dy, y + dx, glow);
        px(front, x + dy, y - dx, glow);
      }
      if (s !== forkAt) continue;
      const side = rand(i, jag, 9) < 0.5 ? 1 : -1;
      let fx = x;
      let fy = y;
      for (let f = 1; f <= 5; f++) {
        const fk = (rand(i, jag, f, 7) - 0.5) * 1.6;
        fx += (dx - dy * side) * 0.8 - dy * fk;
        fy += (dy + dx * side) * 0.8 + dx * fk;
        px(front, fx, fy, withAlpha(arc, fade * (f < 4 ? 0.9 : 0.5)));
      }
    }
    for (const [ox, oy] of CROSS) px(front, sx + ox, sy + oy, glow);
    px(front, sx, sy, withAlpha(core, fade));
  }
  // Static between the bolts
  for (let s = 0; s < 4; s++) {
    const [x, y] = pick(edge, rand(jag, s, 5));
    px(front, x, y, withAlpha(s ? arc : core, 0.75));
  }
  return { back: [], front };
};

// colors: [engram, highlight, shadow] (legendary purple by default)
const engramOrbit: Drawer = (t, g, colors) => {
  const tone: Record<string, string> = {
    m: toHex(parse(colors[0] ?? '#9B5DE5FF')),
    h: toHex(parse(colors[1] ?? '#EBDDFFFF')),
    d: toHex(parse(colors[2] ?? '#5B2E9EFF')),
  };
  const light = parse(tone.h);
  const back: AuraPixel[] = [];
  const front: AuraPixel[] = [];
  const glow = parse(tone.m);
  // Starts at the front-right of its loop so the still card shows it clear of the body
  const spin = (t / 5200) * Math.PI * 2 - 1.1;
  const cy = bodyMid(g) - 1;
  const at = (a: number) => ({
    x: g.cx + Math.cos(a) * (halfW(g) + 8),
    y: cy + Math.sin(a) * 9,
    layer: Math.sin(a) < 0 ? back : front,
  });
  for (let k = 1; k <= 7; k++) {
    const s = at(spin - k * 0.11);
    px(s.layer, s.x, s.y, withAlpha(k < 3 ? light : glow, 0.8 - k * 0.1));
  }
  const e = at(spin);
  // A 7x7 engram, turning: its shading flips side to side
  const turned = Math.floor(t / 320) % 2 === 0;
  const bob = Math.round(Math.sin(t / 450));
  const halo = withAlpha(glow, 0.35);
  ['..hhm..', '.hhhmm.', 'hhmmmmd', 'hmmmmdd', 'mmmmddd', '.mmddd.', '..ddd..'].forEach((row, y) => {
    for (let x = 0; x < 7; x++) {
      const c = turned ? row[x] : row[6 - x];
      if (c !== '.') px(e.layer, e.x - 3 + x, e.y - 3 + y + bob, tone[c]);
    }
  });
  for (const [dx, dy] of [[-4, 0], [4, 0], [0, -4], [0, 4]]) px(e.layer, e.x + dx, e.y + dy + bob, halo);
  return { back, front };
};

// colors: [wisp, bright]
const voidWisps: Drawer = (t, g, colors) => {
  const wisp = parse(colors[0] ?? '#7B3FD6FF');
  const bright = parse(colors[1] ?? '#CDA8FFFF');
  const back: AuraPixel[] = [];
  const front: AuraPixel[] = [];
  // A dark rim: the body drawn a pixel out each way behind itself, breathing
  const rim = withAlpha(wisp, 0.35 + 0.2 * Math.sin(t / 500));
  for (const [dx, dy] of CROSS) for (const run of g.runs) px(back, run.x + dx, run.y + dy, rim, run.w);
  const upper = g.edge.filter(([, y]) => y < bodyMid(g) + halfH(g) * 0.4);
  if (!upper.length) return { back, front };
  for (let i = 0; i < 11; i++) {
    const { round, p } = loop(t, 2400 + i * 290, rand(i, 1) * 4000);
    const [sx, sy] = pick(upper, rand(i, round, 2));
    const layer = i % 3 ? back : front;
    const fade = Math.min(1, p / 0.12) * (1 - p);
    const sway = rand(i, round, 3) * 6;
    // A two-pixel-wide head trailing a thinning tail
    for (let j = 0; j < 6; j++) {
      const q = Math.max(0, p - j * 0.045);
      const x = sx + Math.sin(q * 5 + sway) * 5 * q;
      const y = sy - q * 18;
      const c = withAlpha(j ? wisp : bright, fade * (1 - j / 6));
      px(layer, x, y, c, j < 3 ? 2 : 1);
    }
  }
  return { back, front };
};

// colors: [thread, glint]
const strandWeave: Drawer = (t, g, colors) => {
  const thread = parse(colors[0] ?? '#3FDC86FF');
  const glint = parse(colors[1] ?? '#D2FFE2FF');
  const back: AuraPixel[] = [];
  const front: AuraPixel[] = [];
  const r = halfW(g) + 4;
  const low = g.feet - halfH(g) * 0.35;
  const rise = halfH(g) * 1.3;
  const seen = new Set<string>();
  // Two threads spiralling once up around it, half a turn apart, so they cross like a
  // weave in front and behind
  for (const strand of [0, Math.PI]) {
    const runner = (t / 1800 + strand / Math.PI / 2) % 1;
    for (let n = 0; n <= 320; n++) {
      const s = n / 320;
      const a = s * Math.PI * 2 + t / 1300 + strand;
      const x = Math.round(g.cx + Math.sin(a) * r);
      const y = Math.round(low - s * rise);
      if (seen.has(`${x},${y}`)) continue;
      seen.add(`${x},${y}`);
      const near = Math.cos(a) > 0;
      const ends = Math.min(1, s / 0.15, (1 - s) / 0.15);
      const lit = Math.abs(s - runner) < 0.05;
      px(near ? front : back, x, y, withAlpha(lit ? glint : thread, ends * (near ? 0.9 : 0.6)));
    }
  }
  return { back, front };
};

// colors: [nearest echo, farthest echo]
const afterimage: Drawer = (t, g, colors) => {
  const near = parse(colors[0] ?? '#6FD3FFFF');
  const far = parse(colors[1] ?? '#B48CFFFF');
  const back: AuraPixel[] = [];
  const spread = 3 + Math.sin(t / 650);
  for (let k = 3; k >= 1; k--) {
    const dx = -g.facing * Math.round(spread * k);
    const dy = Math.round(Math.sin(t / 650 - k * 0.7) * 0.8);
    const color = withAlpha(mix(near, far, (k - 1) / 2), [0.5, 0.32, 0.18][k - 1]);
    for (const run of g.runs) px(back, run.x + dx, run.y + dy, color, run.w);
  }
  return { back, front: [] };
};

// colors: [flame base, flame middle, flame tip, ember]
const kindled: Drawer = (t, g, colors) => {
  const base = parse(colors[0] ?? '#FFD86BFF');
  const mid = parse(colors[1] ?? '#FF6A2BFF');
  const tip = parse(colors[2] ?? '#C2361BFF');
  const ember = parse(colors[3] ?? '#FFF6D8FF');
  const back: AuraPixel[] = [];
  const front: AuraPixel[] = [];
  // Not off its legs or feet, or it looks like it's standing in a fire
  const tops = g.tops.filter(([, y]) => y < bodyMid(g) + halfH(g) * 0.3);
  if (!tops.length) return { back, front };
  const jump = Math.floor(t / 70);
  for (const [x, y] of tops) {
    const lick = (0.5 + 0.5 * Math.sin(t / 160 + x * 1.7)) * (0.55 + 0.45 * Math.sin(t / 470 + x * 0.55));
    const h = Math.round(lick * 4 + rand(x, jump) * 1.4);
    for (let j = 1; j <= h; j++) {
      const k = j / (h + 1);
      const c = k < 0.4 ? base : k < 0.75 ? mid : tip;
      // Behind, so a flame off its back never covers its head
      px(back, x + (j > 2 && rand(x, j, jump) < 0.3 ? 1 : 0), y - j, withAlpha(c, 1 - k * 0.5));
    }
  }
  for (let i = 0; i < 7; i++) {
    const { round, p } = loop(t, 1300 + i * 210, rand(i, 4) * 3000);
    const [sx, sy] = pick(tops, rand(i, round));
    const flicker = rand(i, Math.floor(t / 90)) < 0.85 ? 1 : 0.3;
    px(front, sx + Math.sin(p * 7 + i) * 2, sy - 3 - p * 16, withAlpha(mix(ember, tip, p), (1 - p) * flicker));
  }
  return { back, front };
};

// colors: [shard, shard shade, frost]
const frozenMoment: Drawer = (t, g, colors) => {
  const ice = parse(colors[0] ?? '#D4F4FFFF');
  const shade = parse(colors[1] ?? '#4C7BE0FF');
  const frost = parse(colors[2] ?? '#FFFFFFFF');
  const back: AuraPixel[] = [];
  const front: AuraPixel[] = [];
  // Shards circle for MOVE ms, then time stops for HOLD ms: their clock only runs while moving
  const MOVE = 2400;
  const HOLD = 1300;
  const cycle = Math.floor(t / (MOVE + HOLD));
  const within = t % (MOVE + HOLD);
  const frozen = within > MOVE;
  const tau = cycle * MOVE + Math.min(within, MOVE);
  const rx = halfW(g) + 7;
  const cy = bodyMid(g) - 1;
  for (let i = 0; i < 6; i++) {
    const a = tau / 900 + (i / 6) * Math.PI * 2;
    const x = g.cx + Math.cos(a) * rx;
    const y = cy + Math.sin(a) * 7 + Math.sin(tau / 400 + i) * 1.2;
    const behind = Math.sin(a) < 0;
    const layer = behind ? back : front;
    const far = behind ? 0.6 : 1;
    // A slanted shard leaning the way it's flying
    const lean = Math.sin(a) < 0 ? 1 : -1;
    for (let s = -2; s <= 3; s++) {
      px(layer, x + s * lean * 0.6, y - s, withAlpha(s === 3 ? frost : s < 0 ? shade : ice, far));
      if (s > -2 && s < 2) px(layer, x + s * lean * 0.6 + 1, y - s, withAlpha(shade, far));
    }
    if (!frozen) continue;
    const k = tri(((within - MOVE) / HOLD) * 2 - 1);
    for (const [dx, dy] of CROSS) px(layer, x + dx * 2, y + 0.5 + dy * 2, withAlpha(frost, k * 0.7 * far));
  }
  if (frozen) {
    // Frost motes hanging perfectly still while time is stopped
    const k = Math.min(1, (within - MOVE) / 200, (MOVE + HOLD - within) / 300);
    for (let m = 0; m < 14; m++) {
      const x = g.left - 6 + rand(m, cycle) * (g.right - g.left + 12);
      const y = g.top - 4 + rand(m, cycle, 2) * (g.feet - g.top + 2);
      px(front, x, y, withAlpha(frost, k));
      if (m % 3) continue;
      for (const [dx, dy] of CROSS) px(front, x + dx, y + dy, withAlpha(frost, k * 0.4));
    }
  }
  return { back, front };
};

// Keep in sync with AURA_KINDS in lightlings/core/auras.py
export const AURA_KINDS: Record<string, Drawer> = {
  halo,
  twinkle,
  fireflies,
  petals,
  'arc-crackle': arcCrackle,
  'engram-orbit': engramOrbit,
  'void-wisps': voidWisps,
  'strand-weave': strandWeave,
  afterimage,
  kindled,
  'frozen-moment': frozenMoment,
};

// palette tells the solid body from translucent pixels (the ground shadow)
export function auraGeometry(rows: string[], head?: [number, number] | null, palette?: string[]): AuraGeometry {
  const solid = (row: string | undefined, x: number) => {
    const c = row?.[x];
    if (!c || c === '.') return false;
    const color = palette?.[INDEX_CHARS.indexOf(c)];
    return !color || color.length < 9 || color.endsWith('FF');
  };
  let left = Infinity;
  let right = -1;
  let top = Infinity;
  let bottom = -1;
  let feet = -1;
  const edge: [number, number][] = [];
  const tops: [number, number][] = [];
  const runs: AuraGeometry['runs'] = [];
  rows.forEach((row, y) => {
    let start = -1;
    for (let x = 0; x <= row.length; x++) {
      const isSolid = solid(row, x);
      if (isSolid && start < 0) start = x;
      if (!isSolid && start >= 0) {
        runs.push({ x: start, y, w: x - start });
        start = -1;
      }
      if (x === row.length || row[x] === '.') continue;
      left = Math.min(left, x);
      right = Math.max(right, x);
      top = Math.min(top, y);
      bottom = Math.max(bottom, y);
      if (!isSolid) continue;
      feet = Math.max(feet, y);
      const open = !solid(rows[y - 1], x);
      if (open || !solid(row, x - 1) || !solid(row, x + 1) || !solid(rows[y + 1], x)) edge.push([x, y]);
      if (open) tops.push([x, y]);
    }
  });
  if (right < 0) {
    return { left: 0, right: 0, top: 0, bottom: 0, cx: 0, mid: 0, headX: 0, headTop: 0, feet: 0, facing: 1, edge, tops, runs };
  }
  const cx = (left + right) / 2;
  const headX = head?.[0] ?? cx;
  return {
    left,
    right,
    top,
    bottom,
    cx,
    mid: (top + bottom) / 2,
    headX,
    headTop: head?.[1] ?? top,
    feet: feet < 0 ? bottom : feet,
    facing: headX >= cx ? 1 : -1,
    edge,
    tops,
    runs,
  };
}
