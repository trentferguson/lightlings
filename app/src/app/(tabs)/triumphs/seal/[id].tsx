import * as Haptics from 'expo-haptics';
import { useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { ActivityIndicator, StyleSheet, View } from 'react-native';

import { ProgressBar } from '@/components/progress-bar';
import { ThemedText } from '@/components/themed-text';
import { Card } from '@/components/ui/card';
import { DiamondCheck } from '@/components/ui/diamond-check';
import { PillButton } from '@/components/ui/pill-button';
import { Screen } from '@/components/ui/screen';
import { SealEmblem } from '@/components/ui/seal-emblem';
import { Colors, Radius, Spacing } from '@/constants/theme';
import { useApiData } from '@/hooks/use-api-data';
import { api, type SealObjective } from '@/lib/api';

export default function SealScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const data = useApiData(api.triumphs);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const seal = data.data?.seals.find((s) => s.id === id);
  const wearing = data.data?.title?.seal_id === id;

  const toggleTitle = async () => {
    if (!seal || saving) return;
    setSaving(true);
    setError(null);
    try {
      await api.setTitle(wearing ? null : seal.id);
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
      await data.reloadQuietly();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Screen nativeHeader refreshing={data.refreshing} onRefresh={data.reload}>
      {data.loading && <ActivityIndicator color={Colors.textSecondary} />}
      {(data.error || error) && (
        <ThemedText type="small" themeColor="danger">
          {data.error ?? error}
        </ThemedText>
      )}
      {data.data && !seal && (
        <ThemedText type="small" themeColor="textSecondary">
          This seal isn&apos;t in seals.yaml anymore.
        </ThemedText>
      )}

      {seal && (
        <>
          <View
            style={[
              styles.hero,
              {
                experimental_backgroundImage: `radial-gradient(circle at 50% 30%, ${seal.color}38 0%, ${seal.color}00 65%)`,
              },
            ]}>
            <SealEmblem icon={seal.icon} color={seal.color} size={112} dim={!seal.complete} />
            <ThemedText type="subtitle" style={styles.center}>
              {seal.name}
            </ThemedText>
            <ThemedText type="small" themeColor="textSecondary" style={styles.center}>
              Earns the title{' '}
              <ThemedText type="smallBold" style={{ color: seal.color }}>
                {seal.title}
              </ThemedText>
            </ThemedText>
            <View style={styles.heroProgress}>
              <ProgressBar value={seal.completed / seal.total} height={6} color={seal.color} />
              <ThemedText type="small" themeColor="textSecondary" style={styles.center}>
                <ThemedText type="pixel" themeColor="text">
                  {seal.completed}/{seal.total}
                </ThemedText>{' '}
                objectives
              </ThemedText>
            </View>
            {seal.complete ? (
              <PillButton
                label={wearing ? 'Take off title' : 'Wear title'}
                variant={wearing ? 'ghost' : 'primary'}
                color={Colors.accent}
                busy={saving}
                onPress={toggleTitle}
              />
            ) : (
              <ThemedText type="small" themeColor="textMuted" style={styles.center}>
                Complete every objective to earn the title.
              </ThemedText>
            )}
          </View>

          <Card style={styles.objectives}>
            {seal.objectives.map((o) => (
              <Objective key={o.name} objective={o} color={seal.color} />
            ))}
          </Card>
        </>
      )}
    </Screen>
  );
}

function Objective({ objective, color }: { objective: SealObjective; color: string }) {
  const { complete, progress, target } = objective;
  return (
    <View
      style={styles.objective}
      accessible
      accessibilityLabel={`${objective.name}: ${objective.description} ${
        complete ? 'Complete.' : `${progress} of ${target}.`
      }`}>
      <View style={styles.checkSlot}>
        <DiamondCheck checked={complete} color={color} />
      </View>
      <View style={styles.objectiveText}>
        <ThemedText type="smallBold" themeColor={complete ? 'textSecondary' : 'text'}>
          {objective.name}
        </ThemedText>
        <ThemedText type="small" themeColor="textSecondary">
          {objective.description}
        </ThemedText>
        {!complete && target > 1 && (
          <View style={styles.objectiveProgress}>
            <View style={styles.grow}>
              <ProgressBar value={progress / target} height={5} color={color} />
            </View>
            <ThemedText type="pixel" themeColor="textMuted" style={styles.smallPixel}>
              {progress}/{target}
            </ThemedText>
          </View>
        )}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  hero: {
    alignItems: 'center',
    gap: Spacing.two,
    paddingVertical: Spacing.four,
    paddingHorizontal: Spacing.three,
    borderRadius: Radius.xl,
    borderWidth: 1,
    borderColor: Colors.border,
    backgroundColor: Colors.backgroundElement,
  },
  heroProgress: { width: '70%', gap: Spacing.one + 2, marginVertical: Spacing.one },
  center: { textAlign: 'center' },
  objectives: { gap: Spacing.three },
  objective: { flexDirection: 'row', gap: Spacing.three - 4, alignItems: 'flex-start' },
  // Matches the smallBold title's lineHeight (20)
  checkSlot: { height: 20, justifyContent: 'center' },
  objectiveText: { flex: 1, gap: 2 },
  objectiveProgress: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two, marginTop: 4 },
  grow: { flex: 1 },
  smallPixel: { fontSize: 15, lineHeight: 18 },
});
