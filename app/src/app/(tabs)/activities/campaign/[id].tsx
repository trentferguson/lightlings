import { Stack, useLocalSearchParams } from 'expo-router';
import { useCallback } from 'react';
import { ActivityIndicator, StyleSheet, View } from 'react-native';

import { GoalRung } from '@/components/goal-rung';
import { ThemedText } from '@/components/themed-text';
import { Card } from '@/components/ui/card';
import { DiamondCheck } from '@/components/ui/diamond-check';
import { Screen } from '@/components/ui/screen';
import { ScreenTitle } from '@/components/ui/screen-title';
import { Colors, Radius, Spacing } from '@/constants/theme';
import { useApiData } from '@/hooks/use-api-data';
import { useGoalToggle } from '@/hooks/use-goal-toggle';
import { api, type Content, type Goal } from '@/lib/api';
import { countVariant } from '@/lib/progress';

export default function CampaignDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  // Stable per id, as useApiData requires
  const fetchCampaign = useCallback(() => api.content(id), [id]);
  const campaign = useApiData(fetchCampaign);
  const { busyGoalId, error: toggleError, toggle } = useGoalToggle(campaign.reloadQuietly);

  const data = campaign.data;

  return (
    <Screen nativeHeader refreshing={campaign.refreshing} onRefresh={campaign.reload}>
      <Stack.Screen options={{ title: '' }} />

      {campaign.loading && <ActivityIndicator color={Colors.textSecondary} />}
      {(campaign.error || toggleError) && (
        <ThemedText type="small" themeColor="danger">
          {campaign.error ?? toggleError}
        </ThemedText>
      )}

      {data && (
        <>
          <ScreenTitle
            title={data.name}
            progress={{
              done: data.completed_goals,
              total: data.total_goals,
              xpEarned: data.xp_earned,
              xpTotal: data.xp_total,
            }}
          />
          <View style={styles.variantRow}>
            <VariantSummary label="Normal" {...countVariant(data, 'normal')} />
            <VariantSummary label="Legendary" {...countVariant(data, 'legendary')} />
          </View>

          {data.children.map((mission, index) => (
            <MissionCard
              key={mission.id}
              mission={mission}
              number={index + 1}
              busyGoalId={busyGoalId}
              onToggle={toggle}
            />
          ))}
        </>
      )}
    </Screen>
  );
}

function VariantSummary({ label, done, total }: { label: string; done: number; total: number }) {
  const complete = total > 0 && done === total;
  return (
    <Card style={styles.variantCard}>
      <DiamondCheck checked={complete} />
      <ThemedText type="small" themeColor="textSecondary" style={styles.variantLabel}>
        {label}
      </ThemedText>
      <ThemedText type="pixel" themeColor={complete ? 'accent' : 'text'}>
        {done}/{total}
      </ThemedText>
    </Card>
  );
}

function MissionCard({
  mission,
  number,
  busyGoalId,
  onToggle,
}: {
  mission: Content;
  number: number;
  busyGoalId: string | null;
  onToggle: (goal: Goal) => void;
}) {
  const complete = mission.total_goals > 0 && mission.completed_goals === mission.total_goals;
  return (
    <Card style={styles.missionCard}>
      <View style={styles.missionHeader}>
        <View style={[styles.number, complete && styles.numberDone]}>
          <ThemedText type="pixel" themeColor={complete ? 'accent' : 'textSecondary'}>
            {number}
          </ThemedText>
        </View>
        <ThemedText type="heading" style={styles.missionName}>
          {mission.name}
        </ThemedText>
      </View>
      <View>
        {mission.goals.map((goal) => (
          <GoalRung
            key={goal.id}
            goal={goal}
            busy={busyGoalId === goal.id}
            onPress={() => onToggle(goal)}
          />
        ))}
      </View>
    </Card>
  );
}

const styles = StyleSheet.create({
  variantRow: { flexDirection: 'row', gap: Spacing.three },
  variantCard: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.two + 2,
    paddingVertical: Spacing.two + 4,
  },
  variantLabel: { flex: 1 },
  missionCard: { gap: Spacing.one },
  missionHeader: { flexDirection: 'row', alignItems: 'center', gap: Spacing.three - 4 },
  number: {
    minWidth: 30,
    height: 30,
    paddingHorizontal: Spacing.one,
    borderRadius: Radius.sm,
    borderWidth: 1,
    borderColor: Colors.border,
    backgroundColor: Colors.backgroundSelected,
    alignItems: 'center',
    justifyContent: 'center',
  },
  numberDone: { borderColor: `${Colors.accent}66`, backgroundColor: `${Colors.accent}14` },
  missionName: { flex: 1 },
});
