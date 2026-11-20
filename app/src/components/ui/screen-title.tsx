import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';

import { ProgressBar } from '@/components/progress-bar';
import { ThemedText } from '@/components/themed-text';
import { Colors, Spacing } from '@/constants/theme';

type Progress = { done: number; total: number; xpEarned: number; xpTotal: number };

type Props = {
  title: string;
  // Your progress on this tab: goals done / total, and XP earned / available. Gold, like
  // the player level - completing goals is what earns player XP.
  progress?: Progress;
  right?: ReactNode;
};

export function ScreenTitle({ title, progress, right }: Props) {
  return (
    <View style={styles.container}>
      <View style={styles.titleRow}>
        <ThemedText type="subtitle" style={styles.title} numberOfLines={1}>
          {title}
        </ThemedText>
        {right}
      </View>
      {progress && <ProgressLines progress={progress} />}
    </View>
  );
}

// The bar and its two counts on their own, for a screen that puts something between
// the title and the progress (Activities: its section pills)
export function ProgressSummary({ progress }: { progress: Progress }) {
  return (
    <View style={styles.summary}>
      <ProgressLines progress={progress} />
    </View>
  );
}

function ProgressLines({ progress }: { progress: Progress }) {
  return (
    <>
      <ProgressBar
        value={progress.done / Math.max(progress.total, 1)}
        height={8}
        color={Colors.accent}
      />
      <View style={styles.stats}>
        <ThemedText type="small" themeColor="textSecondary">
          <ThemedText type="pixel" themeColor="text">
            {progress.done}/{progress.total}
          </ThemedText>{' '}
          goals
        </ThemedText>
        <ThemedText type="small" themeColor="textMuted">
          <ThemedText type="pixel" themeColor="accent">
            {progress.xpEarned.toLocaleString()}
          </ThemedText>
          <ThemedText type="pixel" themeColor="textMuted">
            /{progress.xpTotal.toLocaleString()}
          </ThemedText>{' '}
          XP
        </ThemedText>
      </View>
    </>
  );
}

export function sumProgress(
  items: { completed_goals: number; total_goals: number; xp_earned: number; xp_total: number }[],
) {
  return items.reduce(
    (acc, c) => ({
      done: acc.done + c.completed_goals,
      total: acc.total + c.total_goals,
      xpEarned: acc.xpEarned + c.xp_earned,
      xpTotal: acc.xpTotal + c.xp_total,
    }),
    { done: 0, total: 0, xpEarned: 0, xpTotal: 0 },
  );
}

const styles = StyleSheet.create({
  container: { gap: Spacing.two, paddingHorizontal: Spacing.one, marginBottom: Spacing.one },
  summary: { gap: Spacing.two, paddingHorizontal: Spacing.one },
  titleRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two },
  title: { flex: 1 },
  stats: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline' },
});
