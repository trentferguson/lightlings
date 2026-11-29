// An animated pixel companion. Frames come from the backend (content/companions/*):
// "idle" frames loop, "blink" flashes every few seconds, "hop" plays on celebrate.
// Mood poses: "sleep" is held while asleep (falls back to "blink", eyes shut), and
// "happy" is flashed now and then in a good mood (skipped if the sheet has none).
import { useEffect, useMemo, useRef, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import Animated, {
  Easing,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withSequence,
  withTiming,
} from 'react-native-reanimated';

import { AuraLayer } from '@/components/companion-aura';
import { PixelSprite } from '@/components/pixel-sprite';
import type { Aura, CompanionData, CompanionVariant } from '@/lib/api';
import { AURA_KINDS, auraGeometry, STILL_MS } from '@/lib/auras';
import { animatedPalette, isAnimated, SKIN_FPS } from '@/lib/skin-animation';

// Target on-screen size; the actual scale is the nearest whole number so pixels
// stay square (64px sprite -> 3x, 32px -> 6x)
const DISPLAY_SIZE = 192;

// Per companion (`idle_ms`); this is the fallback, the same as the backend's default
const IDLE_FRAME_MS = 550;
const BLINK_EVERY_MS = 4200;
const BLINK_MS = 140;
const HOP_MS = 900;
const HAPPY_EVERY_MS = 5200;
const HAPPY_MS = 1200;

type Props = {
  companion: CompanionData;
  variant?: CompanionVariant;
  // Points per sprite pixel - whole numbers keep pixels square. Defaults to whatever
  // lands closest to DISPLAY_SIZE.
  scale?: number;
  celebrate?: number;
  onPress?: () => void;
  // Hold the sleeping pose (no idle bob or blinking)
  asleep?: boolean;
  happy?: boolean;
  // Draw every solid pixel in this one color, frozen on the first frame -
  // how locked companions show in the collection
  silhouette?: string;
  // Frozen on its first frame: for lists of companions (the picker, skin swatches),
  // where only one needs to move and each animated one costs every frame it has
  still?: boolean;
  // Drawn around it (lib/auras.ts). Only where it lives: Home and Customize.
  aura?: Aura | null;
};

// Milliseconds since it started, ticking at `fps` while `running` - drives animated skins
// and auras together, so a companion with both re-renders once a tick, not twice
export function useClock(running: boolean, fps: number) {
  const [t, setT] = useState(STILL_MS);
  useEffect(() => {
    if (!running) return;
    const start = Date.now() - STILL_MS;
    const tick = setInterval(() => setT(Date.now() - start), 1000 / fps);
    return () => clearInterval(tick);
  }, [running, fps]);
  return running ? t : STILL_MS;
}

export function Companion({
  companion,
  variant,
  scale: scaleProp,
  celebrate = 0,
  onPress,
  silhouette,
  asleep = false,
  happy = false,
  still = false,
  aura = null,
}: Props) {
  const scale = scaleProp ?? Math.max(1, Math.round(DISPLAY_SIZE / companion.width));
  // Silhouettes stay still, same as when the user asks for reduced motion
  const reduceMotion = useReducedMotion() || silhouette !== undefined || still;
  const [idleIndex, setIdleIndex] = useState(0);
  const [blinking, setBlinking] = useState(false);
  const [hopping, setHopping] = useState(false);
  const [beaming, setBeaming] = useState(false);
  const hopTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lift = useSharedValue(0);

  const palette = useMemo(
    () =>
      companion.palette.map((c) => {
        // Keep translucent pixels (shadows) as-is so the silhouette still sits on the ground
        if (silhouette) return c.endsWith('FF') ? `${silhouette}FF` : c;
        return variant?.colors[c] ?? c;
      }),
    [companion.palette, variant, silhouette],
  );
  const animatedSkin = !silhouette && isAnimated(variant);
  const drawAura = silhouette ? undefined : aura ? AURA_KINDS[aura.kind] : undefined;
  // Without motion the skin holds its own colors and the aura a still frame
  const t = useClock(!reduceMotion && (animatedSkin || !!drawAura), SKIN_FPS);
  const livePalette = useMemo(
    () => (animatedSkin && variant && !reduceMotion ? animatedPalette(palette, variant, t) : palette),
    [animatedSkin, variant, reduceMotion, palette, t],
  );
  const geometry = useMemo(
    () =>
      auraGeometry(
        (companion.frames.find((f) => f.name === 'idle') ?? companion.frames[0]).rows,
        companion.head,
        companion.palette,
      ),
    [companion.frames, companion.head, companion.palette],
  );
  const auraFrame = useMemo(
    () => (drawAura && aura ? drawAura(t, geometry, aura.colors) : null),
    [drawAura, aura, t, geometry],
  );

  // A pose held by repeating a frame in the sheet is still only drawn once: each frame maps
  // to a layer, and identical frames share one
  const layers = useMemo(() => {
    const byRows = new Map<string, number>();
    const unique: CompanionData['frames'] = [];
    const layerOf = companion.frames.map((frame) => {
      const key = frame.rows.join('\n');
      let layer = byRows.get(key);
      if (layer === undefined) {
        layer = unique.length;
        byRows.set(key, layer);
        unique.push(frame);
      }
      return layer;
    });
    return { unique, layerOf };
  }, [companion.frames]);

  const idleFrames = companion.frames.filter((f) => f.name === 'idle');
  const blinkFrame = companion.frames.find((f) => f.name === 'blink');
  const hopFrame = companion.frames.find((f) => f.name === 'hop');
  const sleepFrame = companion.frames.find((f) => f.name === 'sleep') ?? blinkFrame;
  const happyFrame = companion.frames.find((f) => f.name === 'happy');

  // One duration for every idle frame, or one per frame (a pose held, then a quick flick)
  const idleMs = companion.idle_ms ?? IDLE_FRAME_MS;
  const frameMs = Array.isArray(idleMs)
    ? (idleMs[idleIndex % idleMs.length] ?? IDLE_FRAME_MS)
    : idleMs;

  useEffect(() => {
    if (reduceMotion || asleep) return;
    const next = setTimeout(() => setIdleIndex((i) => i + 1), frameMs);
    return () => clearTimeout(next);
  }, [reduceMotion, asleep, idleIndex, frameMs]);

  useEffect(() => {
    if (reduceMotion || asleep) return;
    const blink = setInterval(() => {
      setBlinking(true);
      setTimeout(() => setBlinking(false), BLINK_MS);
    }, BLINK_EVERY_MS);
    return () => clearInterval(blink);
  }, [reduceMotion, asleep]);

  useEffect(() => {
    if (reduceMotion || asleep || !happy || !happyFrame) return;
    let hide: ReturnType<typeof setTimeout> | undefined;
    const beam = setInterval(() => {
      setBeaming(true);
      hide = setTimeout(() => setBeaming(false), HAPPY_MS);
    }, HAPPY_EVERY_MS);
    return () => {
      clearInterval(beam);
      if (hide) clearTimeout(hide);
      setBeaming(false);
    };
  }, [reduceMotion, asleep, happy, happyFrame]);

  useEffect(() => {
    if (!celebrate) return;
    setHopping(true);
    if (hopTimer.current) clearTimeout(hopTimer.current);
    hopTimer.current = setTimeout(() => setHopping(false), HOP_MS);
    if (!reduceMotion) {
      const up = -scale * 5;
      lift.value = withSequence(
        withTiming(up, { duration: 170, easing: Easing.out(Easing.quad) }),
        withTiming(0, { duration: 170, easing: Easing.in(Easing.quad) }),
        withTiming(up * 0.6, { duration: 140, easing: Easing.out(Easing.quad) }),
        withTiming(0, { duration: 140, easing: Easing.in(Easing.quad) }),
      );
    }
  }, [celebrate]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => () => {
    if (hopTimer.current) clearTimeout(hopTimer.current);
  }, []);

  const liftStyle = useAnimatedStyle(() => ({ transform: [{ translateY: lift.value }] }));

  const current =
    (hopping && hopFrame) ||
    (asleep && sleepFrame) ||
    (beaming && happyFrame) ||
    (blinking && blinkFrame) ||
    idleFrames[idleIndex % Math.max(idleFrames.length, 1)] ||
    companion.frames[0];

  const currentLayer = layers.layerOf[companion.frames.indexOf(current)] ?? 0;

  // Animated, every distinct frame is drawn once and stacked; switching frames only flips
  // opacity, since rebuilding a 64x64 SVG twice a second would be wasted work. Without
  // motion only the frame on show is drawn (a rare hop just redraws it).
  const shown = reduceMotion
    ? [{ frame: layers.unique[currentLayer], layer: currentLayer }]
    : layers.unique.map((frame, layer) => ({ frame, layer }));
  return (
    <Pressable onPress={onPress} disabled={!onPress} accessibilityLabel={companion.name}>
      <Animated.View
        style={[{ width: companion.width * scale, height: companion.height * scale }, liftStyle]}>
        {auraFrame && (
          <AuraLayer pixels={auraFrame.back} width={companion.width} height={companion.height} scale={scale} />
        )}
        {shown.map(({ frame, layer }) => (
          <View
            key={layer}
            style={[StyleSheet.absoluteFill, { opacity: layer === currentLayer ? 1 : 0 }]}>
            <PixelSprite
              rows={frame.rows}
              // Hidden frames keep the still palette, so only the one on show redraws
              palette={layer === currentLayer ? livePalette : palette}
              width={companion.width}
              height={companion.height}
              scale={scale}
            />
          </View>
        ))}
        {auraFrame && (
          <AuraLayer pixels={auraFrame.front} width={companion.width} height={companion.height} scale={scale} />
        )}
      </Animated.View>
    </Pressable>
  );
}
