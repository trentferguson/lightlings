// Today's wishes as a constellation on the wish card's night sky: one star per wish in
// the daily limit, left to right, drawn from the start of the day. Granted wishes are
// lit, the current one is dim (glowing once it's ready to grant), the rest are faint
// outlines. Starts over at the daily reset.
import { useEffect, useMemo } from 'react';
import { StyleSheet, View } from 'react-native';
import Animated, {
  Easing,
  useAnimatedProps,
  useReducedMotion,
  useSharedValue,
  withRepeat,
  withTiming,
} from 'react-native-reanimated';
import Svg, { Circle, Line, Path } from 'react-native-svg';

import { ThemedText } from '@/components/themed-text';
import { Colors } from '@/constants/theme';

// Sits beside the wish text, so it's narrow (~158pt for 7) and about 3 lines tall
const HEIGHT = 72;

// Same shape as PixelStar, drawn into one shared Svg here
const SHAPE = ['...X...', '...X...', '..XXX..', 'XXXXXXX', '..XXX..', '...X...', '...X...'];
const CELL = 3;
const HALF = (SHAPE.length * CELL) / 2;

type Point = { x: number; y: number };
type Layout = { stars: Point[]; edges: [number, number][] };

// Always marches left to right so the day reads in order; uneven gaps and heights
// that wander up and down (not a strict zigzag) make it look like a constellation.
// Gaps are tight, so the height swings are wide to keep neighbours ~29pt+ apart.
const GAPS = [20, 24, 19, 23, 20, 24, 22, 20];
const HEIGHTS = [44, 16, 32, 58, 22, 48, 14, 36];

function layoutFor(limit: number): Layout {
  let x = 14;
  const stars = Array.from({ length: limit }, (_, i) => {
    if (i > 0) x += GAPS[(i - 1) % GAPS.length];
    return { x, y: HEIGHTS[i % HEIGHTS.length] };
  });
  return { stars, edges: stars.slice(1).map((_, i) => [i, i + 1] as [number, number]) };
}

const AnimatedCircle = Animated.createAnimatedComponent(Circle);

function starPath({ x: cx, y: cy }: Point) {
  let d = '';
  SHAPE.forEach((row, y) => {
    [...row].forEach((cell, x) => {
      if (cell === 'X') d += `M${cx - HALF + x * CELL} ${cy - HALF + y * CELL}h${CELL}v${CELL}h-${CELL}z`;
    });
  });
  return d;
}

type Props = {
  granted: number;
  limit: number;
  ready: boolean;
  // Small text in the corner (e.g. "1/2" for a multi-run wish)
  note?: string;
};

export function WishConstellation({ granted, limit, ready, note }: Props) {
  const { stars, edges } = useMemo(() => layoutFor(limit), [limit]);
  const width = Math.max(...stars.map((s) => s.x)) + 14;
  const done = granted >= limit;
  const current = done ? null : stars[granted];
  const lit = (i: number) => i < granted;

  const reduceMotion = useReducedMotion();
  const halo = useSharedValue(0.35);
  useEffect(() => {
    if (!ready || reduceMotion) {
      halo.value = 0.35;
      return;
    }
    halo.value = withRepeat(
      withTiming(0.1, { duration: 900, easing: Easing.inOut(Easing.sin) }),
      -1,
      true,
    );
  }, [ready, reduceMotion]); // eslint-disable-line react-hooks/exhaustive-deps
  const haloProps = useAnimatedProps(() => ({ opacity: halo.value }));

  const label =
    `${Math.min(granted, limit)} of ${limit} wishes granted today` +
    (ready ? ', the next is ready to grant' : '');

  return (
    <View style={styles.wrap} accessible accessibilityLabel={label}>
      {note && (
        <ThemedText type="pixel" themeColor="textSecondary" style={styles.note}>
          {note}
        </ThemedText>
      )}

      <Svg width={width} height={HEIGHT}>
        {edges.map(([a, b]) => {
          const intoCurrent = !done && (b === granted || a === granted) && lit(a) !== lit(b);
          const opacity = lit(a) && lit(b) ? 0.65 : intoCurrent ? (ready ? 0.6 : 0.3) : 0.1;
          return (
            <Line
              key={`l${a}-${b}`}
              x1={stars[a].x}
              y1={stars[a].y}
              x2={stars[b].x}
              y2={stars[b].y}
              stroke={Colors.void}
              strokeOpacity={opacity}
              strokeWidth={1.5}
              strokeDasharray={intoCurrent && !ready ? '3 4' : undefined}
            />
          );
        })}

        {stars.map((s, i) =>
          lit(i) ? <Circle key={`h${i}`} cx={s.x} cy={s.y} r={10} fill={Colors.void} opacity={0.14} /> : null,
        )}
        {current && ready && (
          <AnimatedCircle cx={current.x} cy={current.y} r={14} fill={Colors.void} animatedProps={haloProps} />
        )}

        {stars.map((s, i) => {
          const isCurrent = i === granted && !done;
          return (
            <Path
              key={`s${i}`}
              d={starPath(s)}
              fill={isCurrent && ready ? '#F3E2FF' : Colors.void}
              fillOpacity={lit(i) || (isCurrent && ready) ? 1 : isCurrent ? 0.3 : 0.12}
            />
          );
        })}
        {stars.map((s, i) =>
          lit(i) || (i === granted && ready) ? (
            <Path
              key={`g${i}`}
              d={`M${s.x - CELL / 2} ${s.y - CELL / 2}h${CELL}v${CELL}h-${CELL}z`}
              fill="#FFFFFF"
            />
          ) : null,
        )}
      </Svg>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { height: HEIGHT, alignItems: 'center', justifyContent: 'center' },
  note: { position: 'absolute', right: 0, bottom: 2, fontSize: 14, lineHeight: 16 },
});
