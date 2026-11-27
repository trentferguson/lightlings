// Step 4: your first companion - a pick if the choice unlocked more than one, otherwise
// just meeting the starter. Saving the history choice here, last, is what ends onboarding.
import * as Haptics from '@/lib/haptics';
import { useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, View } from 'react-native';

import { Companion } from '@/components/companion';
import { OnboardingPage, Speaking } from '@/components/onboarding';
import { ThemedText } from '@/components/themed-text';
import { Card } from '@/components/ui/card';
import { PillButton } from '@/components/ui/pill-button';
import { Colors, Radius, Spacing } from '@/constants/theme';
import { useApiData } from '@/hooks/use-api-data';
import { api, type CompanionData, type HistoryMode } from '@/lib/api';
import { finishOnboarding } from '@/lib/onboarding';

export default function CompanionScreen() {
  const params = useLocalSearchParams<{ mode: string; level: string }>();
  const mode: HistoryMode = params.mode === 'fresh' ? 'fresh' : 'full';
  const level = Number(params.level) || 1;
  const companions = useApiData(api.companions);
  const [picked, setPicked] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const all = companions.data?.companions ?? [];
  // By the level this choice starts you at - the server's `unlocked` still reflects full
  // history until the choice is saved
  const unlocked = all.filter((c) => c.unlock_level <= level);
  const locked = all.filter((c) => c.unlock_level > level);
  const chosen =
    unlocked.find((c) => c.id === picked) ??
    unlocked.find((c) => c.id === companions.data?.active?.companion_id) ??
    unlocked[0];
  const meeting = unlocked.length === 1;

  const finish = async () => {
    if (!chosen) return;
    setSaving(true);
    setError(null);
    try {
      await api.setHistory(mode);
      await api.setActiveCompanion({ companion_id: chosen.id });
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
      finishOnboarding();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setSaving(false);
    }
  };

  if (!chosen) {
    return (
      <OnboardingPage
        footer={
          companions.error ? <PillButton label="Try again" onPress={companions.reload} /> : null
        }>
        <View style={styles.loading}>
          {companions.error ? (
            <ThemedText type="small" themeColor="danger" style={styles.center}>
              {companions.error}
            </ThemedText>
          ) : (
            <ActivityIndicator color={Colors.textSecondary} />
          )}
        </View>
      </OnboardingPage>
    );
  }

  const signature = chosen.traits[0];
  return (
    <OnboardingPage
      footer={
        <>
          {error && (
            <ThemedText type="small" themeColor="danger" style={styles.center}>
              {error}
            </ThemedText>
          )}
          <PillButton
            label={meeting ? "Let's go" : `Meet ${chosen.name}`}
            onPress={finish}
            busy={saving}
          />
        </>
      }>
      <View style={styles.heading}>
        <ThemedText type="subtitle">
          {meeting ? `Meet ${chosen.name}` : 'Pick your first companion'}
        </ThemedText>
        <ThemedText themeColor="textSecondary">
          {meeting
            ? 'Your first companion. More join you as you level up.'
            : 'You can swap any time. More join you as you level up.'}
        </ThemedText>
      </View>

      {meeting ? (
        <Speaking companion={chosen} line="Hi! Where are we going first?" />
      ) : (
        <View role="radiogroup" style={styles.grid}>
          {unlocked.map((c) => (
            <PickCard key={c.id} companion={c} selected={c.id === chosen.id} onPress={() => setPicked(c.id)} />
          ))}
        </View>
      )}

      {signature && (
        <Card style={styles.trait}>
          <View style={styles.traitHead}>
            <ThemedText type="smallBold" style={styles.flex}>
              {signature.name}
            </ThemedText>
            {chosen.loves && <Loves loves={chosen.loves} />}
          </View>
          <ThemedText type="small" themeColor="textSecondary">
            {signature.description}
          </ThemedText>
        </Card>
      )}

      {locked.length > 0 && (
        <View style={styles.later}>
          <ThemedText type="label" themeColor="textMuted">
            Joining later
          </ThemedText>
          <View style={styles.lockedRow}>
            {locked.map((c) => (
              <View
                key={c.id}
                style={styles.lockedCard}
                accessible
                accessibilityLabel={`A companion who joins at level ${c.unlock_level}`}>
                <Companion companion={c} scale={1} silhouette={Colors.backgroundSelected} />
                <ThemedText type="pixel" themeColor="textSecondary">
                  {`LV ${c.unlock_level}`}
                </ThemedText>
              </View>
            ))}
          </View>
        </View>
      )}
    </OnboardingPage>
  );
}

function PickCard({
  companion,
  selected,
  onPress,
}: {
  companion: CompanionData;
  selected: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="radio"
      accessibilityLabel={companion.name}
      accessibilityState={{ checked: selected }}
      style={({ pressed }) => [styles.pick, selected && styles.pickSelected, pressed && styles.pressed]}>
      <Companion companion={companion} scale={2} />
      <ThemedText type="smallBold">{companion.name}</ThemedText>
    </Pressable>
  );
}

function Loves({ loves }: { loves: string }) {
  return (
    <ThemedText type="small" style={styles.loves}>
      {`Loves ${loves}`}
    </ThemedText>
  );
}

const styles = StyleSheet.create({
  center: { textAlign: 'center' },
  flex: { flex: 1 },
  loading: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  heading: { gap: Spacing.two },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.three - 4 },
  pick: {
    flexBasis: '47%',
    flexGrow: 1,
    alignItems: 'center',
    gap: Spacing.one,
    paddingVertical: Spacing.three - 2,
    borderRadius: Radius.lg,
    backgroundColor: Colors.backgroundElement,
    borderWidth: 2,
    borderColor: Colors.border,
  },
  pickSelected: { borderColor: Colors.accent, backgroundColor: '#1E2233' },
  pressed: { opacity: 0.85 },
  trait: { gap: Spacing.one },
  traitHead: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two },
  loves: {
    color: Colors.bond,
    backgroundColor: `${Colors.bond}1F`,
    paddingHorizontal: 9,
    paddingVertical: 3,
    borderRadius: Radius.pill,
    overflow: 'hidden',
  },
  later: { gap: Spacing.two },
  lockedRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  lockedCard: {
    alignItems: 'center',
    paddingVertical: 6,
    paddingHorizontal: Spacing.one,
    borderRadius: Radius.md,
    backgroundColor: Colors.backgroundElement,
  },
});
