// The "+" slots on Customize's companion window: one each side of the companion, exactly
// where display trinkets stand (habitat-scene.tsx SPOT_X), for spots that are empty.
// Filled spots show the trinket itself - the window makes those tappable. A locked spot
// (left, until prestige) shows a dim star that explains itself when tapped.
import { useEffect } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import Animated, {
  Easing,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withRepeat,
  withTiming,
} from 'react-native-reanimated';

import { SPOT_BOTTOM, SPOT_X } from '@/components/habitat-scene';
import { ThemedText } from '@/components/themed-text';
import { PixelStar } from '@/components/ui/pixel-star';
import { Colors } from '@/constants/theme';
import type { DisplaySpot, TrinketDisplay } from '@/lib/api';

const SIZE = 40;
const BASE_HEIGHT = 245;

type Props = {
  display: TrinketDisplay;
  slots: number;
  stageHeight: number;
  onAdd: (spot: DisplaySpot) => void;
  onLocked: () => void;
};

export function DisplaySlots({ display, slots, stageHeight, onAdd, onLocked }: Props) {
  const bottom = SPOT_BOTTOM * (stageHeight / BASE_HEIGHT);
  return (
    <View pointerEvents="box-none" style={StyleSheet.absoluteFill}>
      {(['left', 'right'] as const).map((spot) => {
        if (display[spot]) return null;
        const locked = spot === 'left' && slots < 2;
        const label = spot === 'left' ? 'Left' : 'Right';
        return (
          <Pressable
            key={spot}
            onPress={locked ? onLocked : () => onAdd(spot)}
            hitSlop={8}
            accessibilityRole="button"
            accessibilityLabel={
              locked ? `${label} display spot, locked` : `Add a trinket to the ${spot} spot`
            }
            style={({ pressed }) => [
              styles.slot,
              { left: `${SPOT_X[spot]}%`, bottom },
              locked && styles.locked,
              pressed && styles.pressed,
            ]}>
            {locked ? (
              <PixelStar scale={2} color={Colors.textMuted} />
            ) : (
              <>
                <Pulse />
                <ThemedText type="pixel" style={styles.plus}>
                  +
                </ThemedText>
              </>
            )}
          </Pressable>
        );
      })}
    </View>
  );
}

function Pulse() {
  const reduceMotion = useReducedMotion();
  const opacity = useSharedValue(reduceMotion ? 0.5 : 0.15);
  useEffect(() => {
    if (reduceMotion) return;
    opacity.value = withRepeat(
      withTiming(0.7, { duration: 1300, easing: Easing.inOut(Easing.sin) }),
      -1,
      true,
    );
  }, [reduceMotion]); // eslint-disable-line react-hooks/exhaustive-deps
  const style = useAnimatedStyle(() => ({ opacity: opacity.value }));
  return <Animated.View pointerEvents="none" style={[styles.ring, style]} />;
}

const styles = StyleSheet.create({
  slot: {
    position: 'absolute',
    width: SIZE,
    height: SIZE,
    marginLeft: -SIZE / 2,
    borderRadius: SIZE / 2,
    borderWidth: 1.5,
    borderStyle: 'dashed',
    borderColor: 'rgba(255, 255, 255, 0.45)',
    backgroundColor: 'rgba(25, 28, 43, 0.55)',
    alignItems: 'center',
    justifyContent: 'center',
  },
  locked: { borderColor: 'rgba(255, 255, 255, 0.18)', backgroundColor: 'rgba(0, 0, 0, 0.25)' },
  ring: {
    position: 'absolute',
    top: -4,
    left: -4,
    right: -4,
    bottom: -4,
    borderRadius: SIZE,
    borderWidth: 2,
    borderColor: Colors.void,
  },
  plus: { color: 'rgba(255, 255, 255, 0.85)', fontSize: 26, lineHeight: 30 },
  pressed: { opacity: 0.6, transform: [{ scale: 0.94 }] },
});
