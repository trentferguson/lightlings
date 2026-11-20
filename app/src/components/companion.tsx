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

import { PixelSprite } from '@/components/pixel-sprite';
import type { CompanionData, CompanionVariant } from '@/lib/api';

// Target on-screen size; the actual scale is the nearest whole number so pixels
// stay square (64px sprite -> 3x, 32px -> 6x)
const DISPLAY_SIZE = 192;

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
};

export function Companion({
  companion,
  variant,
  scale: scaleProp,
  celebrate = 0,
  onPress,
  silhouette,
  asleep = false,
  happy = false,
}: Props) {
  const scale = scaleProp ?? Math.max(1, Math.round(DISPLAY_SIZE / companion.width));
  // Silhouettes stay still, same as when the user asks for reduced motion
  const reduceMotion = useReducedMotion() || silhouette !== undefined;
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
  const idleFrames = companion.frames.filter((f) => f.name === 'idle');
  const blinkFrame = companion.frames.find((f) => f.name === 'blink');
  const hopFrame = companion.frames.find((f) => f.name === 'hop');
  const sleepFrame = companion.frames.find((f) => f.name === 'sleep') ?? blinkFrame;
  const happyFrame = companion.frames.find((f) => f.name === 'happy');

  useEffect(() => {
    if (reduceMotion || asleep) return;
    const idle = setInterval(() => setIdleIndex((i) => i + 1), IDLE_FRAME_MS);
    const blink = setInterval(() => {
      setBlinking(true);
      setTimeout(() => setBlinking(false), BLINK_MS);
    }, BLINK_EVERY_MS);
    return () => {
      clearInterval(idle);
      clearInterval(blink);
    };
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

  // Every frame is drawn once and stacked; switching frames only flips opacity, since
  // rebuilding a 64x64 SVG twice a second would be wasted work.
  return (
    <Pressable onPress={onPress} disabled={!onPress} accessibilityLabel={companion.name}>
      <Animated.View
        style={[{ width: companion.width * scale, height: companion.height * scale }, liftStyle]}>
        {companion.frames.map((frame, i) => (
          <View
            key={i}
            style={[StyleSheet.absoluteFill, { opacity: frame === current ? 1 : 0 }]}>
            <PixelSprite
              rows={frame.rows}
              palette={palette}
              width={companion.width}
              height={companion.height}
              scale={scale}
            />
          </View>
        ))}
      </Animated.View>
    </Pressable>
  );
}
