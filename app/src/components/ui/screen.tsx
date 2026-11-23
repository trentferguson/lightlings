import type { ReactNode } from 'react';
import { RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';

import { BottomTabInset, Colors, Spacing } from '@/constants/theme';

type Props = {
  children: ReactNode;
  refreshing?: boolean;
  onRefresh?: () => void;
  // Screens under a native stack header let the header handle the top inset
  nativeHeader?: boolean;
};

// The standard tab screen: dark background, scrolling content with the same
// side padding and spacing as Home, and room for the floating tab bar.
export function Screen({ children, refreshing = false, onRefresh, nativeHeader = false }: Props) {
  // Room for the tab bar plus the home indicator below it. Under a native header, iOS's
  // automatic content inset already adds the bottom safe area.
  const safeBottom = useSafeAreaInsets().bottom;
  const bottomInset = nativeHeader ? 0 : safeBottom;
  const scroll = (
    <ScrollView
      contentInsetAdjustmentBehavior={nativeHeader ? 'automatic' : undefined}
      contentContainerStyle={[
        styles.content,
        nativeHeader && styles.underHeader,
        { paddingBottom: styles.content.paddingBottom + bottomInset },
      ]}
      showsVerticalScrollIndicator={false}
      refreshControl={
        onRefresh ? (
          <RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={Colors.textSecondary} />
        ) : undefined
      }>
      {children}
    </ScrollView>
  );

  return (
    <View style={styles.container}>
      {nativeHeader ? (
        scroll
      ) : (
        <SafeAreaView style={styles.safeArea} edges={['top']}>
          {scroll}
        </SafeAreaView>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: Colors.background },
  safeArea: { flex: 1 },
  content: {
    gap: Spacing.three,
    paddingHorizontal: Spacing.three,
    paddingTop: Spacing.two,
    paddingBottom: BottomTabInset + Spacing.four,
  },
  underHeader: { paddingTop: Spacing.three },
});
