import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { PixelDiamond } from '@/components/ui/pixel-diamond';
import { Colors, Spacing } from '@/constants/theme';

type Props = {
  title: string;
  color?: string;
  icon?: ReactNode;
  right?: ReactNode;
  // A heading above its card rather than inside it: no bullet, lined up with the
  // screen title, and tucked a little closer to the card it names
  plain?: boolean;
};

export function SectionHeader({ title, color = Colors.accent, icon, right, plain = false }: Props) {
  return (
    <View style={[styles.row, plain && styles.plain]}>
      <View style={styles.title}>
        {!plain && (icon ?? <PixelDiamond size={7} color={color} />)}
        <ThemedText type="heading">{title}</ThemedText>
      </View>
      {right}
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: Spacing.two,
  },
  plain: { alignItems: 'baseline', paddingHorizontal: Spacing.one, marginBottom: -6 },
  title: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two + 2 },
});
