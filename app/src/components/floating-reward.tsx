// "+50 Bond" floating up off a card's top-right corner, in the wish card's own reward badge,
// like a pickup in a game. Drawn over the page, so nothing below it moves; it fades on its
// own. An error shows as a plain red pill instead. Remount (key) it to play it again.
import { useEffect } from 'react';
import { AccessibilityInfo, StyleSheet, View } from 'react-native';
import Animated, {
  Easing,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withDelay,
  withSequence,
  withSpring,
  withTiming,
} from 'react-native-reanimated';

import { ThemedText } from '@/components/themed-text';
import { BondBadge } from '@/components/ui/bond-badge';
import { Colors, Radius, Spacing } from '@/constants/theme';

// On screen this long before fading - errors stay to be read. Home clears the message a
// little after both (bondMessage in app/(tabs)/index.tsx).
const HOLD_MS = 2400;
const ERROR_HOLD_MS = 5000;
const RISE = 26;

export function FloatingReward({
  label,
  spoken,
  error,
}: {
  // On the badge: "+50 Bond", "Bond 4!" - or the error
  label: string;
  // What VoiceOver says: the whole sentence, with the companion's name
  spoken: string;
  error: boolean;
}) {
  const reduceMotion = useReducedMotion();
  const shown = useSharedValue(0);
  const rise = useSharedValue(0);

  useEffect(() => {
    // It vanishes by itself, so say it for VoiceOver too
    AccessibilityInfo.announceForAccessibility(spoken);
    shown.value = withSequence(
      withTiming(1, { duration: 180 }),
      withDelay(error ? ERROR_HOLD_MS : HOLD_MS, withTiming(0, { duration: 450 })),
    );
    if (!reduceMotion && !error) {
      rise.value = withSequence(
        withSpring(1, { damping: 14, stiffness: 160 }),
        withDelay(HOLD_MS, withTiming(1.5, { duration: 450, easing: Easing.in(Easing.quad) })),
      );
    }
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const style = useAnimatedStyle(() => ({
    opacity: shown.value,
    transform: [{ translateY: -rise.value * RISE }, { scale: 0.9 + Math.min(rise.value, 1) * 0.1 }],
  }));

  return (
    <View pointerEvents="none" style={styles.anchor}>
      <Animated.View style={style}>
        {error ? (
          <View style={styles.errorPill}>
            <ThemedText type="smallBold" themeColor="danger" numberOfLines={2}>
              {label}
            </ThemedText>
          </View>
        ) : (
          <BondBadge label={label} bright />
        )}
      </Animated.View>
    </View>
  );
}

const styles = StyleSheet.create({
  // Over the card's top-right corner; the pill rises from there
  anchor: {
    position: 'absolute',
    top: -13,
    right: Spacing.two,
    left: Spacing.five,
    alignItems: 'flex-end',
    zIndex: 10,
  },
  errorPill: {
    paddingHorizontal: Spacing.three - 4,
    paddingVertical: Spacing.one + 2,
    borderRadius: Radius.pill,
    borderWidth: 1,
    borderColor: `${Colors.danger}66`,
    // Solid, so it reads over whatever it floats across
    backgroundColor: '#2E1C22',
  },
});
