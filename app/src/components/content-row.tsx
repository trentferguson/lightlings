import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import Animated, { FadeIn, LinearTransition } from 'react-native-reanimated';

import { GoalRung } from '@/components/goal-rung';
import { ThemedText } from '@/components/themed-text';
import { DiamondCheck } from '@/components/ui/diamond-check';
import { Colors, Spacing } from '@/constants/theme';
import type { Content, Goal } from '@/lib/api';

type Props = {
  content: Content;
  busyGoalId: string | null;
  onToggle: (goal: Goal) => void;
  // Off where the list already groups by it (lost sectors under location headings)
  showSubtitle?: boolean;
  separated?: boolean;
};

// Sizes the rows and cards below as one opens or closes, so the list slides instead of
// jumping. Shared with the list card around the rows (Activities).
export const ROW_RESIZE = LinearTransition.duration(220);

// A row per dungeon / exotic mission / lost sector, inside a shared list card. Folded to
// one line with a diamond per rung; tap to open the rungs (dates, XP, manual check-offs).
// Open, the diamonds give way to the XP total - the rungs underneath carry their own.
export function ContentRow({
  content,
  busyGoalId,
  onToggle,
  showSubtitle = true,
  separated = false,
}: Props) {
  const [open, setOpen] = useState(false);
  const subtitle = showSubtitle ? (content.expansion ?? content.location) : null;

  return (
    <Animated.View layout={ROW_RESIZE} style={separated && styles.separated}>
      <Pressable
        onPress={() => setOpen((o) => !o)}
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        accessibilityLabel={`${content.name}, ${content.completed_goals} of ${content.total_goals} goals`}
        accessibilityHint={open ? 'Hides the goals' : 'Shows the goals'}
        style={({ pressed }) => [styles.header, pressed && styles.pressed]}>
        <View style={styles.titleBlock}>
          <ThemedText type="heading">{content.name}</ThemedText>
          {subtitle && (
            <ThemedText type="small" themeColor="textMuted">
              {subtitle}
            </ThemedText>
          )}
        </View>
        {open ? (
          <ThemedText type="small" themeColor="textMuted">
            <ThemedText type="pixel" themeColor="accent">
              {content.xp_earned}
            </ThemedText>
            <ThemedText type="pixel" themeColor="textMuted">
              /{content.xp_total}
            </ThemedText>{' '}
            XP
          </ThemedText>
        ) : (
          // The ladder at a glance: one diamond per rung, easiest -> hardest, so you can see
          // *which* are done, not just how many
          <View style={styles.diamonds}>
            {content.goals.map((goal) => (
              <DiamondCheck key={goal.id} checked={goal.completed} implied={!!goal.implied_by} />
            ))}
          </View>
        )}
      </Pressable>

      {open && (
        <Animated.View entering={FadeIn.duration(200)} style={styles.body}>
          {content.goals.map((goal) => (
            <GoalRung
              key={goal.id}
              goal={goal}
              busy={busyGoalId === goal.id}
              onPress={() => onToggle(goal)}
            />
          ))}
        </Animated.View>
      )}
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  separated: { borderTopWidth: 1, borderTopColor: Colors.border },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.two,
    paddingVertical: Spacing.three - 4,
  },
  titleBlock: { flexShrink: 1, flexGrow: 1, gap: 2 },
  diamonds: { flexDirection: 'row', gap: Spacing.two + 2, paddingHorizontal: Spacing.one },
  pressed: { opacity: 0.7 },
  body: { paddingBottom: Spacing.two },
});
