// Draws a habitat from its data (content/habitats/habitats.yaml): sky gradient, glow,
// stars, optional scenery, the pool of light underfoot and any trinkets on display.
// Used by Home, the Customize preview and its thumbnails, so everything scales with
// the stage height. It all ignores touches (taps reach whatever's underneath) except
// displayed trinkets when given onTrinketPress.
import { type ReactNode, useEffect } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import Animated, {
  Easing,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withDelay,
  withRepeat,
  withTiming,
} from 'react-native-reanimated';

import { TrinketSprite } from '@/components/trinket-sprite';
import type { Habitat, Trinket, TrinketDisplay } from '@/lib/api';

// Used if the server has no habitats configured - the original night sky
export const FALLBACK_HABITAT: Habitat = {
  id: 'night-sky',
  name: 'Night Sky',
  unlock_level: 1,
  unlocked: true,
  sky: ['#1C2245', '#1B2040', '#1A1D33', '#191C2B'],
  glow: '#82DBFF',
  glow_secondary: '#D59DFF',
  ground: '#82DBFF',
  stars: '#DDE6FF',
  bright_stars: '#FFE7B0',
  star_opacity: 0.55,
  decor: [],
  decor_color: null,
};

// "#RRGGBB" or "#RRGGBBAA" -> rgba() with the given alpha (the color's own alpha is dropped)
function rgba(hex: string, alpha: number): string {
  const n = (i: number) => parseInt(hex.slice(i, i + 2), 16);
  return `rgba(${n(1)}, ${n(3)}, ${n(5)}, ${alpha})`;
}


// The sky gradient, pinned to the bottom of its parent. Give it more height than the
// parent if the parent grows (Home's habitat does), so growing reveals sky.
export function HabitatSky({ habitat, height }: { habitat: Habitat; height?: number }) {
  const stops = habitat.sky
    .map((color, i) => `${color} ${Math.round((i / (habitat.sky.length - 1)) * 100)}%`)
    .join(', ');
  return (
    <View
      pointerEvents="none"
      style={[
        styles.sky,
        height ? { height } : StyleSheet.absoluteFill,
        { experimental_backgroundImage: `linear-gradient(180deg, ${stops})` },
      ]}
    />
  );
}


type StageProps = {
  habitat: Habitat;
  height: number;
  dim?: boolean;
  display?: TrinketDisplay;
  onTrinketPress?: (trinket: Trinket) => void;
  children?: ReactNode;
};

// The fixed-size scene pinned to the bottom of its parent: glow, stars, scenery,
// ground light, then `children` on top
export function HabitatStage({
  habitat,
  height,
  dim = false,
  display,
  onTrinketPress,
  children,
}: StageProps) {
  const secondary = habitat.glow_secondary ?? habitat.glow;
  const fade = rgba(habitat.sky[habitat.sky.length - 1], 0);
  const glow = dim
    ? `radial-gradient(circle at 50% 62%, ${rgba(secondary, 0.1)} 0%, ${fade} 55%)`
    : `radial-gradient(circle at 50% 62%, ${rgba(habitat.glow, 0.22)} 0%, ${rgba(secondary, 0.08)} 38%, ${fade} 68%)`;
  const ground = `radial-gradient(circle at 50% 50%, ${rgba(habitat.ground, 0.16)} 0%, ${rgba(habitat.ground, 0.06)} 40%, ${rgba(habitat.ground, 0)} 70%)`;
  const decorColor = habitat.decor_color ?? habitat.glow;
  // Scenery and the ground pool scale with the stage, tuned at Home's 245
  const k = height / 245;

  return (
    <View pointerEvents="box-none" style={[styles.stage, { height }]}>
      <View pointerEvents="none" style={[StyleSheet.absoluteFill, { experimental_backgroundImage: glow }]} />
      {STARS.map((star, i) => (
        <Star key={i} {...star} habitat={habitat} k={k} />
      ))}
      {habitat.decor.includes('traveler') && <Traveler k={k} scale={habitat.traveler_scale ?? 1} />}
      {habitat.decor.includes('motes') && <Motes color={decorColor} k={k} />}
      {habitat.decor.includes('skyline') && (
        <Skyline
          color={decorColor}
          windows={habitat.window_colors?.length ? habitat.window_colors : [WINDOW]}
          k={k}
          snow={habitat.decor.includes('snow')}
          lights={habitat.decor.includes('lights')}
        />
      )}
      {habitat.decor.includes('snow') && <Snow k={k} />}
      {habitat.decor.includes('rain') && <Rain k={k} />}
      {habitat.decor.includes('bloom') && <Bloom k={k} />}
      <View
        pointerEvents="none"
        style={[
          styles.ground,
          {
            width: 260 * k,
            height: 260 * k,
            bottom: (28 - 130) * k,
            experimental_backgroundImage: ground,
          },
        ]}
      />
      {display && <TrinketSpots display={display} k={k} onPress={onTrinketPress} />}
      {children}
    </View>
  );
}


// Where displayed trinkets sit: on the ground either side of the companion, just
// outside its 192pt sprite frame so they never overlap. Centers are % of the stage
// width, tuned on Home's ~358pt card (Customize lines its "+" slots up with these).
export const SPOT_X = { right: 84, left: 16 } as const;
export const SPOT_BOTTOM = 20;
// The rarest tiers get a soft glow in their color
const GLOWING = new Set(['legendary', 'exotic']);

function TrinketSpots({
  display,
  k,
  onPress,
}: {
  display: TrinketDisplay;
  k: number;
  onPress?: (trinket: Trinket) => void;
}) {
  return (
    <View pointerEvents="box-none" style={StyleSheet.absoluteFill}>
      {(['left', 'right'] as const).map((spot) => {
        const trinket = display[spot];
        return trinket ? (
          <TrinketSpot key={spot} trinket={trinket} x={SPOT_X[spot]} k={k} onPress={onPress} />
        ) : null;
      })}
    </View>
  );
}

function TrinketSpot({
  trinket,
  x,
  k,
  onPress,
}: {
  trinket: Trinket;
  x: number;
  k: number;
  onPress?: (trinket: Trinket) => void;
}) {
  // Drawn at 3x like the companions on Home; thumbnails shrink to whole pixels
  const scale = Math.max(1, Math.round(3 * k));
  const w = trinket.width * scale;
  const h = trinket.height * scale;
  const aura = 84 * k;

  return (
    <Pressable
      onPress={onPress ? () => onPress(trinket) : undefined}
      disabled={!onPress}
      pointerEvents={onPress ? 'auto' : 'none'}
      hitSlop={10}
      accessibilityRole={onPress ? 'button' : undefined}
      accessibilityLabel={`${trinket.name}, ${trinket.rarity_name}`}
      style={[
        styles.trinket,
        { left: `${x}%`, marginLeft: -w / 2, bottom: SPOT_BOTTOM * k, width: w, height: h },
      ]}>
      {GLOWING.has(trinket.rarity) && (
        <View
          pointerEvents="none"
          style={[
            styles.aura,
            {
              width: aura,
              height: aura,
              left: (w - aura) / 2,
              top: (h - aura) / 2,
              experimental_backgroundImage: `radial-gradient(circle at 50% 50%, ${rgba(trinket.color, 0.38)} 0%, ${rgba(trinket.color, 0)} 62%)`,
            },
          ]}
        />
      )}
      <View
        pointerEvents="none"
        style={[
          styles.trinketShadow,
          { width: w * 0.8, height: Math.max(3, 6 * k), left: w * 0.1, bottom: -3 * k },
        ]}
      />
      <TrinketSprite trinket={trinket} scale={scale} />
      {trinket.rarity === 'exotic' && (
        <>
          <Glint x={-6 * k} y={4 * k} delay={0} k={k} />
          <Glint x={w + 2 * k} y={14 * k} delay={600} k={k} />
          <Glint x={w - 4 * k} y={-6 * k} delay={1200} k={k} />
        </>
      )}
    </Pressable>
  );
}

function Glint({ x, y, delay, k }: { x: number; y: number; delay: number; k: number }) {
  const reduceMotion = useReducedMotion();
  const opacity = useSharedValue(reduceMotion ? 0.7 : 0);

  useEffect(() => {
    if (reduceMotion) return;
    opacity.value = withDelay(
      delay,
      withRepeat(withTiming(1, { duration: 900, easing: Easing.inOut(Easing.sin) }), -1, true),
    );
  }, [reduceMotion]); // eslint-disable-line react-hooks/exhaustive-deps

  const style = useAnimatedStyle(() => ({ opacity: opacity.value }));
  const size = Math.max(2, Math.round(3 * k));
  return (
    <Animated.View
      pointerEvents="none"
      style={[styles.glint, { left: x, top: y, width: size, height: size }, style]}
    />
  );
}


// Hand-placed so the sky looks composed, not random. x/y are % of the stage;
// negative y sits above it and only shows when Home's habitat grows.
const STARS: StarSpec[] = [
  { x: 14, y: -22, size: 2 },
  { x: 44, y: -30, size: 3, twinkle: 1800 },
  { x: 82, y: -14, size: 2 },
  { x: 62, y: -40, size: 2 },
  { x: 8, y: 14, size: 3, twinkle: 0 },
  { x: 22, y: 36, size: 2 },
  { x: 16, y: 70, size: 2, twinkle: 1400 },
  { x: 34, y: 10, size: 2 },
  { x: 70, y: 12, size: 3, twinkle: 700 },
  { x: 86, y: 28, size: 2 },
  { x: 91, y: 62, size: 3, twinkle: 2100 },
  { x: 78, y: 78, size: 2 },
  { x: 58, y: 6, size: 2 },
  { x: 5, y: 46, size: 2 },
];

type StarSpec = { x: number; y: number; size: number; twinkle?: number };

function Star({ x, y, size, twinkle, habitat, k }: StarSpec & { habitat: Habitat; k: number }) {
  const reduceMotion = useReducedMotion();
  const opacity = useSharedValue(habitat.star_opacity);

  useEffect(() => {
    opacity.value = habitat.star_opacity;
    if (twinkle === undefined || reduceMotion) return;
    opacity.value = withDelay(
      twinkle,
      withRepeat(
        withTiming(habitat.star_opacity * 0.2, { duration: 1600, easing: Easing.inOut(Easing.sin) }),
        -1,
        true,
      ),
    );
  }, [twinkle, reduceMotion, habitat.star_opacity]); // eslint-disable-line react-hooks/exhaustive-deps

  const style = useAnimatedStyle(() => ({ opacity: opacity.value }));
  const px = Math.max(1, Math.round(size * Math.min(1, k + 0.2)));

  return (
    <Animated.View
      pointerEvents="none"
      style={[
        styles.star,
        {
          left: `${x}%`,
          top: `${y}%`,
          width: px,
          height: px,
          backgroundColor: size > 2 ? habitat.bright_stars : habitat.stars,
        },
        style,
      ]}
    />
  );
}


// A pixel city along the bottom - blocky towers with a few lit windows. Heights are
// fractions of the stage; the tall middle-left one is the Tower itself.
const BUILDINGS = [
  { x: 0, w: 9, h: 0.16 },
  { x: 8, w: 7, h: 0.24, lit: [[2, 4]] },
  { x: 14, w: 10, h: 0.19 },
  { x: 23, w: 6, h: 0.33, lit: [[1, 3], [3, 8]] },
  { x: 28, w: 8, h: 0.42, lit: [[2, 5], [4, 12], [2, 18]] },
  { x: 35, w: 5, h: 0.27 },
  { x: 62, w: 7, h: 0.22, lit: [[3, 6]] },
  { x: 68, w: 9, h: 0.3, lit: [[2, 9], [5, 4]] },
  { x: 76, w: 6, h: 0.18 },
  { x: 81, w: 8, h: 0.26, lit: [[3, 7]] },
  { x: 88, w: 12, h: 0.15 },
];
const WINDOW = '#FFD27A';

function Skyline({
  color,
  windows,
  k,
  snow,
  lights,
}: {
  color: string;
  windows: string[];
  k: number;
  snow: boolean;
  lights: boolean;
}) {
  const pixel = Math.max(2, Math.round(3 * k));
  return (
    <View pointerEvents="none" style={StyleSheet.absoluteFill}>
      {BUILDINGS.map((b, i) => (
        <View
          key={i}
          style={[
            styles.building,
            { left: `${b.x}%`, width: `${b.w}%`, height: `${b.h * 100}%`, backgroundColor: color },
          ]}>
          {b.lit?.map(([wx, wy], j) => (
            <View
              key={j}
              style={{
                position: 'absolute',
                left: wx * pixel,
                top: wy * pixel,
                width: pixel,
                height: pixel,
                backgroundColor: windows[(i + j) % windows.length],
                opacity: 0.85,
              }}
            />
          ))}
          {snow && <View style={[styles.snowcap, { height: pixel, left: -1, right: -1 }]} />}
          {lights && (
            <RoofLights
              // Roughly one bulb per 6pt of roof, from the stage scale (thumbnails get fewer)
              count={Math.max(2, Math.round((b.w * k) / 2))}
              top={(snow ? 2 : 1) * pixel}
              pixel={pixel}
              index={i}
            />
          )}
        </View>
      ))}
    </View>
  );
}

const BULBS = ['#FF6B6B', '#FFD27A', '#6BE38F', '#7FC4FF'];

// Two overlaid rows of the same slots, each holding every other bulb, twinkling out of
// phase - so neighbouring bulbs alternate with two animations per roof, not one each
function RoofLights({ count, top, pixel, index }: { count: number; top: number; pixel: number; index: number }) {
  return (
    <>
      {[0, 1].map((phase) => (
        <BulbRow key={phase} count={count} top={top} pixel={pixel} index={index} phase={phase} />
      ))}
    </>
  );
}

function BulbRow({
  count,
  top,
  pixel,
  index,
  phase,
}: {
  count: number;
  top: number;
  pixel: number;
  index: number;
  phase: number;
}) {
  const reduceMotion = useReducedMotion();
  const dimmed = 0.35;
  const opacity = useSharedValue(reduceMotion || phase === 0 ? 1 : dimmed);

  useEffect(() => {
    if (reduceMotion) return;
    opacity.value = withDelay(
      index * 230,
      withRepeat(
        withTiming(phase === 0 ? dimmed : 1, { duration: 900, easing: Easing.inOut(Easing.sin) }),
        -1,
        true,
      ),
    );
  }, [reduceMotion]); // eslint-disable-line react-hooks/exhaustive-deps

  const style = useAnimatedStyle(() => ({ opacity: opacity.value }));
  return (
    <Animated.View style={[styles.bulbs, { top, left: pixel, right: pixel }, style]}>
      {Array.from({ length: count }, (_, slot) => (
        <View
          key={slot}
          style={{
            width: pixel,
            height: pixel,
            backgroundColor: slot % 2 === phase ? BULBS[(index + slot) % BULBS.length] : 'transparent',
          }}
        />
      ))}
    </Animated.View>
  );
}

function Traveler({ k, scale }: { k: number; scale: number }) {
  const base = 64 * k;
  const d = base * scale;
  // A bigger Traveler keeps the default one's bottom-left edge and grows up and right,
  // into the sky Home reveals above the stage, rather than down onto the companion
  const shift = base - d;
  return (
    <View
      pointerEvents="none"
      style={[
        styles.traveler,
        {
          width: d * 2.2,
          height: d * 2.2,
          transform: [{ translateX: shift * 0.6 }, { translateY: shift * 1.6 }],
        },
      ]}>
      <View
        style={[
          StyleSheet.absoluteFill,
          {
            experimental_backgroundImage:
              'radial-gradient(circle at 50% 50%, rgba(255, 244, 224, 0.28) 0%, rgba(255, 244, 224, 0) 62%)',
          },
        ]}
      />
      <View
        style={{
          width: d,
          height: d,
          borderRadius: d / 2,
          experimental_backgroundImage: 'linear-gradient(135deg, #FFF9EF 0%, #E9DFD8 55%, #B9AEC2 100%)',
        }}
      />
    </View>
  );
}

const MOTES = [
  { x: 12, y: 78, delay: 0 },
  { x: 26, y: 60, delay: 1400 },
  { x: 38, y: 86, delay: 700 },
  { x: 64, y: 72, delay: 2100 },
  { x: 74, y: 90, delay: 300 },
  { x: 86, y: 64, delay: 1700 },
  { x: 50, y: 92, delay: 2600 },
  { x: 92, y: 84, delay: 1000 },
];

function Motes({ color, k }: { color: string; k: number }) {
  return (
    <View pointerEvents="none" style={StyleSheet.absoluteFill}>
      {MOTES.map((m, i) => (
        <Mote key={i} {...m} color={color} k={k} />
      ))}
    </View>
  );
}

function Mote({ x, y, delay, color, k }: { x: number; y: number; delay: number; color: string; k: number }) {
  const reduceMotion = useReducedMotion();
  const t = useSharedValue(reduceMotion ? 0.4 : 0);

  useEffect(() => {
    if (reduceMotion) return;
    t.value = withDelay(delay, withRepeat(withTiming(1, { duration: 4200, easing: Easing.linear }), -1, false));
  }, [reduceMotion]); // eslint-disable-line react-hooks/exhaustive-deps

  const rise = 70 * k;
  const style = useAnimatedStyle(() => ({
    opacity: Math.sin(t.value * Math.PI) * 0.9,
    transform: [{ translateY: -t.value * rise }, { translateX: Math.sin(t.value * 6) * 4 * k }],
  }));
  const size = Math.max(2, Math.round(3 * k));

  return (
    <Animated.View
      style={[
        styles.mote,
        { left: `${x}%`, top: `${y}%`, width: size, height: size, backgroundColor: color },
        style,
      ]}
    />
  );
}

// x/y are % of the stage where a flake starts falling; negative y starts in the sky
// above it, which shows when Home's habitat grows
const FLAKES = [
  { x: 6, y: -50, size: 2, delay: 0, duration: 7600 },
  { x: 30, y: -44, size: 3, delay: 2600, duration: 6800 },
  { x: 54, y: -52, size: 2, delay: 1200, duration: 8200 },
  { x: 78, y: -40, size: 2, delay: 3800, duration: 7200 },
  { x: 94, y: -30, size: 3, delay: 600, duration: 6400 },
  { x: 18, y: -18, size: 2, delay: 4400, duration: 7800 },
  { x: 44, y: -12, size: 2, delay: 1800, duration: 7000 },
  { x: 66, y: -20, size: 3, delay: 3200, duration: 8400 },
  { x: 86, y: -6, size: 2, delay: 5000, duration: 6600 },
  { x: 10, y: 14, size: 3, delay: 2200, duration: 6200 },
  { x: 36, y: 22, size: 2, delay: 400, duration: 7400 },
  { x: 60, y: 8, size: 2, delay: 4800, duration: 6900 },
  { x: 90, y: 30, size: 2, delay: 1500, duration: 7700 },
  { x: 24, y: 46, size: 2, delay: 3500, duration: 6000 },
  { x: 72, y: 44, size: 3, delay: 900, duration: 6500 },
  { x: 50, y: 58, size: 2, delay: 2900, duration: 5600 },
];
const SNOW = '#F2F6FF';

function Snow({ k }: { k: number }) {
  return (
    <View pointerEvents="none" style={StyleSheet.absoluteFill}>
      {FLAKES.map((f, i) => (
        <Flake key={i} {...f} k={k} />
      ))}
    </View>
  );
}

function Flake({
  x,
  y,
  size,
  delay,
  duration,
  k,
}: {
  x: number;
  y: number;
  size: number;
  delay: number;
  duration: number;
  k: number;
}) {
  const reduceMotion = useReducedMotion();
  const t = useSharedValue(reduceMotion ? 0.5 : 0);

  useEffect(() => {
    if (reduceMotion) return;
    t.value = withDelay(delay, withRepeat(withTiming(1, { duration, easing: Easing.linear }), -1, false));
  }, [reduceMotion]); // eslint-disable-line react-hooks/exhaustive-deps

  const fall = 110 * k;
  const sway = 5 * k;
  const style = useAnimatedStyle(() => ({
    opacity: Math.sin(t.value * Math.PI) * 0.85,
    transform: [{ translateY: t.value * fall }, { translateX: Math.sin(t.value * Math.PI * 3 + x) * sway }],
  }));
  const px = Math.max(1, Math.round(size * Math.min(1, k + 0.2)));

  return (
    <Animated.View
      style={[styles.flake, { left: `${x}%`, top: `${y}%`, width: px, height: px }, style]}
    />
  );
}

// Like the flakes, but quicker, longer and slanted. x/y are % of the stage where a drop starts
const DROPS = [
  { x: 4, y: -48, delay: 0, duration: 900 },
  { x: 17, y: -30, delay: 350, duration: 820 },
  { x: 29, y: -52, delay: 120, duration: 960 },
  { x: 41, y: -20, delay: 600, duration: 860 },
  { x: 53, y: -44, delay: 250, duration: 920 },
  { x: 65, y: -26, delay: 720, duration: 800 },
  { x: 77, y: -50, delay: 80, duration: 940 },
  { x: 89, y: -34, delay: 480, duration: 870 },
  { x: 99, y: -14, delay: 180, duration: 900 },
  { x: 10, y: 6, delay: 540, duration: 840 },
  { x: 35, y: 14, delay: 300, duration: 880 },
  { x: 59, y: 2, delay: 660, duration: 820 },
  { x: 83, y: 10, delay: 40, duration: 900 },
  { x: 23, y: 34, delay: 420, duration: 780 },
  { x: 71, y: 30, delay: 200, duration: 800 },
  { x: 47, y: 44, delay: 580, duration: 760 },
  { x: 95, y: 40, delay: 380, duration: 780 },
];
const RAIN = '#A8D8FF';

function Rain({ k }: { k: number }) {
  return (
    <View pointerEvents="none" style={StyleSheet.absoluteFill}>
      {DROPS.map((d, i) => (
        <Drop key={i} {...d} k={k} />
      ))}
    </View>
  );
}

function Drop({ x, y, delay, duration, k }: { x: number; y: number; delay: number; duration: number; k: number }) {
  const reduceMotion = useReducedMotion();
  const t = useSharedValue(reduceMotion ? 0.5 : 0);

  useEffect(() => {
    if (reduceMotion) return;
    t.value = withDelay(delay, withRepeat(withTiming(1, { duration, easing: Easing.linear }), -1, false));
  }, [reduceMotion]); // eslint-disable-line react-hooks/exhaustive-deps

  const fall = 150 * k;
  const style = useAnimatedStyle(() => ({
    opacity: Math.sin(t.value * Math.PI) * 0.55,
    transform: [{ translateY: t.value * fall }, { translateX: -t.value * fall * 0.22 }, { rotate: '12deg' }],
  }));

  return (
    <Animated.View
      style={[
        styles.drop,
        { left: `${x}%`, top: `${y}%`, width: Math.max(1, Math.round(k)), height: Math.max(5, 10 * k) },
        style,
      ]}
    />
  );
}

// Pale flowers along the ground, kept to the edges: the middle is the companion's and
// the trinket spots (SPOT_X) sit just inside these
const FLOWERS = [
  { x: 2.5, tall: false },
  { x: 7, tall: true },
  { x: 25, tall: false },
  { x: 75, tall: true },
  { x: 93, tall: false },
  { x: 97.5, tall: true },
];
const PETAL = '#FFF4E0';
const FLOWER_HEART = '#FFD27A';
const STEM = '#6FAF7A';

function Bloom({ k }: { k: number }) {
  const p = Math.max(1, Math.round(2 * k));
  return (
    <View pointerEvents="none" style={StyleSheet.absoluteFill}>
      {FLOWERS.map((f, i) => {
        const stem = (f.tall ? 7 : 5) * p;
        return (
          <View key={i} style={[styles.flower, { left: `${f.x}%`, bottom: 6 * k, marginLeft: -1.5 * p, width: 3 * p, height: stem + 3 * p }]}>
            <View style={{ position: 'absolute', left: p, bottom: 0, width: p, height: stem, backgroundColor: STEM }} />
            <View style={{ position: 'absolute', left: p, top: 0, width: p, height: 3 * p, backgroundColor: PETAL }} />
            <View style={{ position: 'absolute', left: 0, top: p, width: 3 * p, height: p, backgroundColor: PETAL }} />
            <View style={{ position: 'absolute', left: p, top: p, width: p, height: p, backgroundColor: FLOWER_HEART }} />
          </View>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  sky: { position: 'absolute', left: 0, right: 0, bottom: 0 },
  stage: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    alignItems: 'center',
    justifyContent: 'flex-end',
  },
  ground: { position: 'absolute', transform: [{ scaleY: 0.2 }] },
  star: { position: 'absolute' },
  building: { position: 'absolute', bottom: 0 },
  // Top-left: the top-right corner belongs to Home's Customize badge
  traveler: {
    position: 'absolute',
    top: '2%',
    left: '2%',
    alignItems: 'center',
    justifyContent: 'center',
  },
  mote: { position: 'absolute' },
  flake: { position: 'absolute', backgroundColor: SNOW },
  snowcap: { position: 'absolute', top: 0, backgroundColor: SNOW, opacity: 0.9 },
  drop: { position: 'absolute', backgroundColor: RAIN },
  flower: { position: 'absolute' },
  bulbs: { position: 'absolute', flexDirection: 'row', justifyContent: 'space-between' },
  trinket: { position: 'absolute' },
  aura: { position: 'absolute', borderRadius: 999 },
  trinketShadow: {
    position: 'absolute',
    borderRadius: 999,
    backgroundColor: 'rgba(0, 0, 0, 0.35)',
  },
  glint: { position: 'absolute', backgroundColor: '#FFF4C8' },
});
