// Little effects that play around the companion in its habitat: the speech bubble,
// hearts when petted, Zzz's while asleep and sparkles when excited. Everything is
// drawn in code, so it works for any companion without new art.
import { useEffect, useRef, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import Animated, {
  Easing,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withDelay,
  withRepeat,
  withSequence,
  withSpring,
  withTiming,
} from 'react-native-reanimated';
import { scheduleOnRN } from 'react-native-worklets';

import { ThemedText } from '@/components/themed-text';
import { PixelHeart } from '@/components/ui/pixel-heart';
import { Colors, Fonts, Radius, Spacing } from '@/constants/theme';


// Timing shared with the habitat (companion-hero.tsx) so the two stay in step: opening,
// the habitat grows and then the bubble pops in; closing, the bubble fades out
// completely and then the habitat shrinks.
export const BUBBLE_IN_DELAY_MS = 200;
export const BUBBLE_OUT_MS = 180;
export const BUBBLE_TOP = 22;

// A pale, chunky-bordered bubble with a little tail, like dialogue in a pixel RPG. Pops
// in whenever `text` changes; `text = null` fades it out. `onHeight` reports the
// measured height so the habitat can grow just enough. Tapping it calls `onDismiss`.
export function SpeechBubble({
  text,
  onHeight,
  onDismiss,
}: {
  text: string | null;
  onHeight?: (height: number) => void;
  onDismiss?: () => void;
}) {
  const reduceMotion = useReducedMotion();
  const pop = useSharedValue(0);
  // What's on screen. Lags `text` on the way out so the old line can fade instead of
  // vanishing the moment `text` goes null.
  const [shown, setShown] = useState<string | null>(text);
  const showing = useRef(false);

  useEffect(() => {
    const delay = showing.current ? 40 : BUBBLE_IN_DELAY_MS;
    showing.current = !!text;
    if (!text) {
      if (reduceMotion) {
        pop.value = 0;
        setShown(null);
        return;
      }
      pop.value = withTiming(0, { duration: BUBBLE_OUT_MS, easing: Easing.in(Easing.quad) }, (done) => {
        'worklet';
        if (done) scheduleOnRN(setShown, null);
      });
      return;
    }
    setShown(text);
    pop.value = reduceMotion
      ? 1
      : withSequence(
          withTiming(0, { duration: 0 }),
          withDelay(delay, withSpring(1, { damping: 15, stiffness: 170 })),
        );
  }, [text, reduceMotion]); // eslint-disable-line react-hooks/exhaustive-deps

  const style = useAnimatedStyle(() => ({
    opacity: Math.min(1, pop.value * 1.4),
    transform: [{ scale: 0.92 + pop.value * 0.08 }, { translateY: (1 - pop.value) * 8 }],
  }));

  return (
    <Animated.View
      // Only the bubble itself is tappable (and only while it's up) - the space around it
      // still reaches the companion and the sky
      pointerEvents={text && onDismiss ? 'box-none' : 'none'}
      style={[styles.bubbleWrap, style]}
      accessibilityLiveRegion="polite"
      accessibilityElementsHidden={!text}>
      {shown && (
        <Pressable
          onPress={onDismiss}
          disabled={!onDismiss}
          hitSlop={8}
          accessibilityRole="button"
          accessibilityHint="Dismisses the message"
          style={styles.bubble}
          onLayout={(e) => onHeight?.(e.nativeEvent.layout.height)}>
          <ThemedText style={styles.bubbleText}>{shown}</ThemedText>
          <View style={styles.tail} />
        </Pressable>
      )}
    </Animated.View>
  );
}


type FloatingHeartSpec = { id: number; dx: number; delay: number; scale: number };

export function HeartBurst({ burst }: { burst: number }) {
  const [hearts, setHearts] = useState<FloatingHeartSpec[]>([]);
  const nextId = useRef(0);

  useEffect(() => {
    if (!burst) return;
    const batch = Array.from({ length: 3 }, (_, i) => ({
      id: nextId.current++,
      dx: (Math.random() - 0.5) * 90,
      delay: i * 110,
      scale: Math.random() < 0.4 ? 3 : 2,
    }));
    setHearts((h) => [...h, ...batch]);
    const ids = new Set(batch.map((b) => b.id));
    const t = setTimeout(() => setHearts((h) => h.filter((x) => !ids.has(x.id))), 1600);
    return () => clearTimeout(t);
  }, [burst]);

  return (
    <View pointerEvents="none" style={styles.effectLayer}>
      {hearts.map((h) => (
        <FloatingHeart key={h.id} {...h} />
      ))}
    </View>
  );
}

function FloatingHeart({ dx, delay, scale }: FloatingHeartSpec) {
  const t = useSharedValue(0);
  useEffect(() => {
    t.value = withDelay(delay, withTiming(1, { duration: 1150, easing: Easing.out(Easing.quad) }));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const style = useAnimatedStyle(() => ({
    opacity: t.value === 0 ? 0 : 1 - t.value * t.value,
    transform: [
      { translateX: dx + Math.sin(t.value * 6) * 6 },
      { translateY: -t.value * 90 },
    ],
  }));

  return (
    <Animated.View style={[styles.heart, style]}>
      <PixelHeart fill={1} scale={scale} />
    </Animated.View>
  );
}


export function SleepyZs({ active }: { active: boolean }) {
  if (!active) return null;
  return (
    <View pointerEvents="none" style={styles.zLayer}>
      {[0, 1, 2].map((i) => (
        <DriftingZ key={i} index={i} />
      ))}
    </View>
  );
}

function DriftingZ({ index }: { index: number }) {
  const reduceMotion = useReducedMotion();
  const t = useSharedValue(reduceMotion ? 0.5 : 0);

  useEffect(() => {
    if (reduceMotion) return;
    t.value = withDelay(
      index * 900,
      withRepeat(withTiming(1, { duration: 2700, easing: Easing.linear }), -1, false),
    );
  }, [reduceMotion]); // eslint-disable-line react-hooks/exhaustive-deps

  const style = useAnimatedStyle(() => ({
    opacity: Math.sin(t.value * Math.PI),
    transform: [{ translateX: t.value * 26 }, { translateY: -t.value * 46 }],
  }));

  return (
    <Animated.Text style={[styles.z, { fontSize: 17 + index * 5 }, style]}>z</Animated.Text>
  );
}


const SPARKLES = [
  { x: 24, y: 30, delay: 0 },
  { x: 74, y: 24, delay: 350 },
  { x: 80, y: 58, delay: 700 },
  { x: 18, y: 62, delay: 1050 },
  { x: 50, y: 12, delay: 500 },
];

export function Sparkles({ active }: { active: boolean }) {
  const reduceMotion = useReducedMotion();
  if (!active || reduceMotion) return null;
  return (
    <View pointerEvents="none" style={StyleSheet.absoluteFill}>
      {SPARKLES.map((s, i) => (
        <Sparkle key={i} {...s} />
      ))}
    </View>
  );
}

function Sparkle({ x, y, delay }: { x: number; y: number; delay: number }) {
  const t = useSharedValue(0);
  useEffect(() => {
    // Four twinkles each, then they settle down - excitement shouldn't be wallpaper
    t.value = withDelay(
      delay,
      withRepeat(
        withSequence(
          withTiming(1, { duration: 420, easing: Easing.out(Easing.quad) }),
          withTiming(0, { duration: 520, easing: Easing.in(Easing.quad) }),
        ),
        4,
        false,
      ),
    );
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const style = useAnimatedStyle(() => ({
    opacity: t.value,
    transform: [{ scale: 0.4 + t.value * 0.6 }],
  }));

  return (
    <Animated.View style={[styles.sparkle, { left: `${x}%`, top: `${y}%` }, style]}>
      <View style={[styles.sparkleBar, styles.sparkleH]} />
      <View style={[styles.sparkleBar, styles.sparkleV]} />
      <View style={styles.sparkleCore} />
    </Animated.View>
  );
}

const BUBBLE_BG = '#F4F1FA';
const BUBBLE_INK = '#1A1C2C';
const SPARKLE = '#FFE7B0';

const styles = StyleSheet.create({
  bubbleWrap: {
    position: 'absolute',
    top: BUBBLE_TOP,
    left: Spacing.four,
    right: Spacing.four,
    alignItems: 'center',
    zIndex: 5,
  },
  bubble: {
    maxWidth: 280,
    paddingHorizontal: Spacing.three - 2,
    paddingVertical: Spacing.two,
    borderRadius: Radius.md,
    borderWidth: 2,
    borderColor: BUBBLE_INK,
    backgroundColor: BUBBLE_BG,
  },
  bubbleText: {
    fontFamily: Fonts.bodyBold,
    fontSize: 14,
    lineHeight: 19,
    color: BUBBLE_INK,
    textAlign: 'center',
  },
  // A square turned 45deg and half-hidden behind the bubble's bottom edge
  tail: {
    position: 'absolute',
    bottom: -7,
    left: '50%',
    marginLeft: -6,
    width: 12,
    height: 12,
    backgroundColor: BUBBLE_BG,
    borderRightWidth: 2,
    borderBottomWidth: 2,
    borderColor: BUBBLE_INK,
    transform: [{ rotate: '45deg' }],
  },
  effectLayer: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 120,
    alignItems: 'center',
  },
  heart: { position: 'absolute' },
  zLayer: {
    position: 'absolute',
    left: '58%',
    bottom: 170,
  },
  z: {
    position: 'absolute',
    fontFamily: Fonts.pixel,
    color: Colors.textSecondary,
  },
  sparkle: { position: 'absolute', width: 12, height: 12 },
  sparkleBar: { position: 'absolute', backgroundColor: SPARKLE },
  sparkleH: { left: 0, top: 4, width: 12, height: 4 },
  sparkleV: { left: 4, top: 0, width: 4, height: 12 },
  sparkleCore: { position: 'absolute', left: 4, top: 4, width: 4, height: 4, backgroundColor: '#FFFFFF' },
});
