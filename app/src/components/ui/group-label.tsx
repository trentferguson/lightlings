import { StyleSheet } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { Spacing } from '@/constants/theme';

// Small tracked label above a group of cards, e.g. a lost sector's destination
export function GroupLabel({ children }: { children: string }) {
  return (
    <ThemedText type="label" themeColor="textMuted" style={styles.label}>
      {children}
    </ThemedText>
  );
}

const styles = StyleSheet.create({
  label: { paddingHorizontal: Spacing.one, marginTop: Spacing.two },
});
