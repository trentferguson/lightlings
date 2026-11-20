import { ActivityIndicator, Pressable, StyleSheet, View } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { DiamondCheck } from '@/components/ui/diamond-check';
import { Colors, Spacing } from '@/constants/theme';
import type { Goal } from '@/lib/api';
import { goalVariantLabel, shortDate, variantLabel } from '@/lib/format';

// Only incomplete goals and the user's own direct ticks can be toggled.
// API-verified and implied rungs follow the data, not the tap.
export function isToggleable(goal: Goal): boolean {
  if (!goal.completed) return true;
  return goal.manually_checked && goal.source === 'manual' && goal.implied_by === null;
}

function completedStatus(goal: Goal): string {
  if (goal.implied_by) return `via ${goalVariantLabel(goal.implied_by)}`;
  if (goal.source === 'manual') return 'Manual · tap to undo';
  if (goal.completed_at) return shortDate(goal.completed_at);
  return 'Before tracking';
}

type Props = {
  goal: Goal;
  busy: boolean;
  onPress: () => void;
  label?: string;
  detail?: string | null;
};

export function GoalRung({ goal, busy, onPress, label, detail }: Props) {
  const toggleable = isToggleable(goal);

  return (
    <Pressable
      onPress={onPress}
      disabled={!toggleable || busy}
      accessibilityRole="checkbox"
      accessibilityState={{ checked: goal.completed, disabled: !toggleable }}
      style={({ pressed }) => [styles.rung, pressed && styles.pressed]}>
      <View style={styles.icon}>
        {busy ? (
          <ActivityIndicator size="small" color={Colors.accent} />
        ) : (
          <DiamondCheck checked={goal.completed} implied={!!goal.implied_by} />
        )}
      </View>
      <View style={styles.text}>
        <ThemedText type="small" themeColor={goal.completed ? 'text' : 'textSecondary'}>
          {label ?? variantLabel(goal.variant)}
        </ThemedText>
        {detail && (
          <ThemedText type="small" themeColor="textMuted">
            {detail}
          </ThemedText>
        )}
      </View>
      {goal.completed ? (
        <ThemedText type="small" themeColor="textMuted">
          {completedStatus(goal)}
        </ThemedText>
      ) : (
        <ThemedText type="pixel" themeColor="textMuted">
          +{goal.xp}{' '}
          <ThemedText type="label" themeColor="textMuted">
            XP
          </ThemedText>
        </ThemedText>
      )}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  rung: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.three - 4,
    paddingVertical: Spacing.two - 2,
  },
  pressed: { opacity: 0.6 },
  icon: { width: 20, alignItems: 'center' },
  text: { flex: 1 },
});
