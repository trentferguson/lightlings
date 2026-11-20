import type { ReactNode } from 'react';
import { StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { Colors, Radius, Spacing } from '@/constants/theme';

// Small tinted chip: FLAWLESS, SOLO, "Resets in 3d". Sits at the start of its
// row by default; pass style (e.g. alignSelf: 'center') to place it otherwise.
export function Tag({
  label,
  color = Colors.textSecondary,
  icon,
  style,
}: {
  label: string;
  color?: string;
  // A small mark before the label, e.g. the trait star
  icon?: ReactNode;
  style?: StyleProp<ViewStyle>;
}) {
  return (
    <View style={[styles.tag, { borderColor: `${color}55`, backgroundColor: `${color}14` }, style]}>
      {icon}
      <ThemedText type="label" style={{ color }}>
        {label}
      </ThemedText>
    </View>
  );
}

// Colors a goal variant by prestige: flawless gold, solo cyan, the rest neutral
export function variantColor(variant: string): string {
  if (variant.includes('flawless')) return Colors.accent;
  if (variant.includes('solo')) return Colors.arc;
  return Colors.textSecondary;
}

const styles = StyleSheet.create({
  tag: {
    alignSelf: 'flex-start',
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.one,
    paddingHorizontal: Spacing.two,
    paddingVertical: 3,
    borderRadius: Radius.pill,
    borderWidth: 1,
  },
});
