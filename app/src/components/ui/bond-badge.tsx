// The pink pixel badge - a pixel heart and a pixel number in a stepped frame. It's a
// wish's reward on the wish card, and the "+50 Bond" that floats up when one is granted.
import type { StyleProp, ViewStyle } from 'react-native';
import { StyleSheet } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { PixelBox } from '@/components/ui/pixel-box';
import { PixelHeart } from '@/components/ui/pixel-heart';
import { Colors, Spacing } from '@/constants/theme';

const COLORS = {
  border: '#9A587A',
  borderBright: Colors.bond,
  fill: '#33213A',
  fillBright: '#45284A',
};

export function BondBadge({
  label,
  bright = false,
  cutBottom,
  style,
}: {
  label: string;
  // Lit up: the wish it's on came true, or it's the reward landing
  bright?: boolean;
  // What's behind its bottom corners, when that isn't the page (the card it sits on)
  cutBottom?: string;
  style?: StyleProp<ViewStyle>;
}) {
  const border = bright ? COLORS.borderBright : COLORS.border;
  return (
    <PixelBox
      fill={border}
      cut={Colors.background}
      cutBottom={cutBottom}
      step={2}
      style={[styles.frame, style]}>
      <PixelBox fill={bright ? COLORS.fillBright : COLORS.fill} cut={border} step={2} style={styles.badge}>
        <PixelHeart fill={1} scale={2} />
        <ThemedText type="pixel" themeColor="bond" style={styles.label}>
          {label}
        </ThemedText>
      </PixelBox>
    </PixelBox>
  );
}

const styles = StyleSheet.create({
  frame: { padding: 2 },
  badge: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.one + 1,
    paddingVertical: 2,
    paddingHorizontal: 8,
  },
  label: { fontSize: 17, lineHeight: 18 },
});
