// A night-sky backdrop for the wish card: a soft glow falling from the top
// centre (toward the companion above) and scattered 2px specks, a few of which
// twinkle. Fills its parent absolutely - put it first so content draws on top.
import { useEffect } from 'react';
import { StyleSheet, View } from 'react-native';
import Animated, {
  Easing,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withDelay,
  withRepeat,
  withTiming,
} from 'react-native-reanimated';
import Svg, { Defs, RadialGradient, Rect, Stop } from 'react-native-svg';

import { Colors } from '@/constants/theme';

// Position in % of the card, brightness, and a twinkle delay (0 = still)
const SPECKS = [
  { left: '5%', top: '12%', o: 0.35, tw: 0 },
  { left: '30%', top: '7%', o: 0.3, tw: 900 },
  { left: '72%', top: '10%', o: 0.4, tw: 0 },
  { left: '93%', top: '18%', o: 0.3, tw: 0 },
  { left: '3%', top: '46%', o: 0.25, tw: 0 },
  { left: '96%', top: '44%', o: 0.35, tw: 1600 },
  { left: '8%', top: '70%', o: 0.3, tw: 400 },
  { left: '24%', top: '84%', o: 0.2, tw: 0 },
  { left: '50%', top: '92%', o: 0.25, tw: 0 },
  { left: '78%', top: '76%', o: 0.3, tw: 0 },
  { left: '91%', top: '88%', o: 0.2, tw: 1100 },
  { left: '60%', top: '58%', o: 0.15, tw: 0 },
] as const;

export function NightSky({ bright }: { bright: boolean }) {
  return (
    <View pointerEvents="none" style={StyleSheet.absoluteFill}>
      <Svg width="100%" height="100%">
        <Defs>
          <RadialGradient id="wishGlow" cx="50%" cy="0%" rx="70%" ry="85%">
            <Stop offset="0" stopColor={Colors.void} stopOpacity={bright ? 0.24 : 0.13} />
            <Stop offset="1" stopColor={Colors.void} stopOpacity={0} />
          </RadialGradient>
        </Defs>
        <Rect width="100%" height="100%" fill="url(#wishGlow)" />
      </Svg>
      {SPECKS.map((s, i) => (
        <Speck
          key={i}
          left={s.left}
          top={s.top}
          opacity={Math.min(1, bright ? s.o * 1.8 : s.o)}
          twinkle={s.tw}
        />
      ))}
    </View>
  );
}

function Speck({
  left,
  top,
  opacity,
  twinkle,
}: {
  left: `${number}%`;
  top: `${number}%`;
  opacity: number;
  twinkle: number;
}) {
  const reduceMotion = useReducedMotion();
  const pulse = useSharedValue(1);
  useEffect(() => {
    if (!twinkle || reduceMotion) return;
    pulse.value = withDelay(
      twinkle,
      withRepeat(withTiming(0.2, { duration: 1400, easing: Easing.inOut(Easing.sin) }), -1, true),
    );
  }, [twinkle, reduceMotion]); // eslint-disable-line react-hooks/exhaustive-deps
  const style = useAnimatedStyle(() => ({ opacity: opacity * pulse.value }));

  return <Animated.View style={[styles.speck, { left, top }, style]} />;
}

const styles = StyleSheet.create({
  speck: { position: 'absolute', width: 2, height: 2, backgroundColor: Colors.void },
});
