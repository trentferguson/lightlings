// Animated skins: a skin's `animate` effects (lightlings/core/skin_effects.py) turned into
// the palette for a moment in time. Only colors change, never pixels, so the sprite's
// paths stay put and each tick just re-fills them.
import type { CompanionVariant, SkinEffect } from '@/lib/api';

// Smooth enough for pixel art, and a fraction of the work of 60fps
export const SKIN_FPS = 15;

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

// Always 0..m, even before 0 (staggered colors start "in the past")
function mod(n: number, m: number) {
  return ((n % m) + m) % m;
}

function tri(x: number) {
  return Math.max(0, 1 - Math.abs(x));
}

function smooth(k: number) {
  return k * k * (3 - 2 * k);
}

// Uneven wobble in -1..1, like a flame (sum of out-of-step waves)
function noise(t: number, seed: number) {
  return (
    (Math.sin(t * 0.0071 + seed) + Math.sin(t * 0.013 + seed * 2.3) + Math.sin(t * 0.029 + seed * 5.1)) /
    3
  );
}

function hueTurn([r, g, b, a]: RGBA, degrees: number): RGBA {
  r /= 255;
  g /= 255;
  b /= 255;
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const l = (max + min) / 2;
  const d = max - min;
  if (d === 0) return [r * 255, g * 255, b * 255, a];
  const s = d / (1 - Math.abs(2 * l - 1));
  let h = max === r ? mod((g - b) / d, 6) : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  h = mod(h * 60 + degrees, 360);
  const f = (n: number) => {
    const k = mod(n + h / 30, 12);
    return l - s * Math.min(l, 1 - l) * Math.max(-1, Math.min(k - 3, 9 - k, 1));
  };
  return [f(0) * 255, f(8) * 255, f(4) * 255, a];
}

type Colors = Map<string, RGBA>;

// Effects that name no colors act on the solid ones, so a flash or a hue turn leaves
// see-through shadows alone
function solid(colors: Colors) {
  return [...colors.keys()].filter((c) => colors.get(c)![3] === 255);
}

function apply(effect: SkinEffect, colors: Colors, t: number) {
  const set = (key: string, change: (now: RGBA) => RGBA) => {
    const now = colors.get(key);
    if (now) colors.set(key, change(now));
  };
  switch (effect.kind) {
    case 'pulse':
      Object.entries(effect.to).forEach(([key, to], i) => {
        const phase = mod(t - i * effect.stagger_ms, effect.ms) / effect.ms;
        const k = 0.5 - 0.5 * Math.cos(phase * Math.PI * 2);
        set(key, (now) => mix(now, parse(to), k));
      });
      break;
    case 'cycle':
      Object.entries(effect.colors).forEach(([key, list], i) => {
        const at = mod(t - i * effect.stagger_ms, effect.ms * list.length);
        const step = Math.floor(at / effect.ms);
        const into = at - step * effect.ms;
        const fadeFrom = effect.ms - effect.fade_ms;
        const k = effect.fade_ms > 0 && into > fadeFrom ? smooth((into - fadeFrom) / effect.fade_ms) : 0;
        set(key, () => mix(parse(list[step % list.length]), parse(list[(step + 1) % list.length]), k));
      });
      break;
    case 'shimmer': {
      const p = mod(t, effect.every_ms) / effect.ms;
      if (p > 1) break;
      const glint = p * (effect.order.length + 2) - 1;
      const to = parse(effect.color);
      effect.order.forEach((key, i) => {
        set(key, (now) => mix(now, to, tri((i - glint) / 1.3) * effect.strength));
      });
      break;
    }
    case 'flash': {
      const into = mod(t, effect.every_ms);
      const on = into < effect.ms * 2 * effect.times && mod(into, effect.ms * 2) < effect.ms;
      if (!on) break;
      const to = parse(effect.color);
      (effect.colors ?? solid(colors)).forEach((key) => set(key, () => to));
      break;
    }
    case 'flicker':
      Object.entries(effect.colors).forEach(([key, list], i) => {
        const at = ((noise(t * effect.speed, i * 1.7) + 1) / 2) * (list.length - 1);
        const from = Math.min(Math.floor(at), list.length - 2);
        set(key, () => mix(parse(list[from]), parse(list[from + 1]), at - from));
      });
      break;
    case 'hue': {
      const turn = (mod(t, effect.ms) / effect.ms) * 360;
      (effect.colors ?? solid(colors)).forEach((key, i) => {
        set(key, (now) => mix(now, hueTurn(now, turn + i * effect.spread), effect.strength));
      });
      break;
    }
  }
}

export function isAnimated(variant?: CompanionVariant | null): boolean {
  return !!variant?.animate?.length;
}

// The palette at `t` ms: the sprite's colors, the skin's swaps, then each effect in order.
// Same order and length as `palette`, so the sprite's color indexes still line up.
export function animatedPalette(palette: string[], variant: CompanionVariant, t: number): string[] {
  const colors: Colors = new Map(palette.map((c) => [c, parse(variant.colors[c] ?? c)]));
  for (const effect of variant.animate ?? []) apply(effect, colors, t);
  return palette.map((c) => toHex(colors.get(c)!));
}
