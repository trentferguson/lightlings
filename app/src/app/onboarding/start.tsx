// Step 2: bring my history, or start fresh. Nothing is saved here - the choice rides
// along to the last step, so backing out (or quitting) changes nothing.
import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, View } from 'react-native';

import { OnboardingPage } from '@/components/onboarding';
import { ThemedText } from '@/components/themed-text';
import { PillButton } from '@/components/ui/pill-button';
import { Colors, Fonts, Radius, Spacing } from '@/constants/theme';
import { useApiData } from '@/hooks/use-api-data';
import { api, type HistoryMode, type HistoryStart } from '@/lib/api';

export default function StartScreen() {
  const history = useApiData(api.history);
  const [choice, setChoice] = useState<HistoryMode>('full');
  const preview = history.data?.preview;
  // Nothing in your history (a brand-new Guardian): both choices are the same
  const nothingToImport = preview?.full.completions === 0;

  const next = (mode: HistoryMode) => {
    if (!preview) return;
    router.push({
      pathname: '/onboarding/progress',
      params: { mode, level: String(preview[mode].level) },
    });
  };

  useEffect(() => {
    if (nothingToImport) router.replace({
      pathname: '/onboarding/progress',
      params: { mode: 'full', level: '1' },
    });
  }, [nothingToImport]);

  if (!preview || nothingToImport) {
    return (
      <OnboardingPage
        footer={
          history.error ? <PillButton label="Try again" onPress={history.reload} /> : null
        }>
        <View style={styles.loading}>
          {history.error ? (
            <ThemedText type="small" themeColor="danger" style={styles.center}>
              {history.error}
            </ThemedText>
          ) : (
            <ActivityIndicator color={Colors.textSecondary} />
          )}
        </View>
      </OnboardingPage>
    );
  }

  const found = preview.full.completions;
  return (
    <OnboardingPage
      footer={
        <>
          {/* One line: wrapped, it left "Settings." alone on the second */}
          <ThemedText
            type="small"
            themeColor="textMuted"
            style={styles.center}
            numberOfLines={1}
            adjustsFontSizeToFit
            minimumFontScale={0.8}>
            Not sure? You can change this later in Settings.
          </ThemedText>
          <PillButton
            label={choice === 'full' ? 'Bring my history' : 'Start fresh'}
            onPress={() => next(choice)}
          />
        </>
      }>
      <View style={styles.heading}>
        <ThemedText type="subtitle">How do you want to start?</ThemedText>
        <ThemedText themeColor="textSecondary">
          {`We found ${found} ${found === 1 ? 'completion' : 'completions'} in your history. ` +
            'They can count from day one, or you can earn everything again.'}
        </ThemedText>
      </View>

      <View role="radiogroup" style={styles.options}>
        <Option
          title="Bring my history"
          badge="Recommended"
          body="Everything you've already done counts. Pick up near where you are in Destiny."
          start={preview.full}
          selected={choice === 'full'}
          onPress={() => setChoice('full')}
        />
        <Option
          title="Start fresh"
          body="Earn it all from Level 1. Your checklist starts empty and fills in as you play."
          start={preview.fresh}
          selected={choice === 'fresh'}
          onPress={() => setChoice('fresh')}
        />
      </View>
    </OnboardingPage>
  );
}

function Option({
  title,
  badge,
  body,
  start,
  selected,
  onPress,
}: {
  title: string;
  badge?: string;
  body: string;
  start: HistoryStart;
  selected: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="radio"
      accessibilityState={{ checked: selected }}
      style={({ pressed }) => [
        styles.option,
        selected && styles.optionSelected,
        pressed && styles.pressed,
      ]}>
      <View style={styles.optionHead}>
        <View style={[styles.radio, selected && styles.radioOn]}>
          {selected && <View style={styles.radioDot} />}
        </View>
        <ThemedText style={styles.optionTitle}>{title}</ThemedText>
        {badge && <ThemedText style={styles.badge}>{badge}</ThemedText>}
      </View>
      <ThemedText style={styles.body}>{body}</ThemedText>
      <View style={styles.stats}>
        <Stat value={`LV ${start.level}`} label="to start" gold />
        <Stat value={String(start.companions)} label={start.companions === 1 ? 'companion' : 'companions'} />
        <Stat value={String(start.habitats)} label={start.habitats === 1 ? 'habitat' : 'habitats'} />
      </View>
    </Pressable>
  );
}

function Stat({ value, label, gold = false }: { value: string; label: string; gold?: boolean }) {
  return (
    <View style={styles.stat}>
      <ThemedText style={[styles.statValue, { color: gold ? Colors.accent : Colors.text }]}>
        {value}
      </ThemedText>
      <ThemedText style={styles.statLabel}>{label}</ThemedText>
    </View>
  );
}

const styles = StyleSheet.create({
  center: { textAlign: 'center' },
  loading: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  heading: { gap: Spacing.two },
  options: { gap: 14 },
  option: {
    gap: 14,
    padding: 18,
    borderRadius: Radius.lg,
    backgroundColor: Colors.backgroundElement,
    borderWidth: 2,
    borderColor: Colors.border,
  },
  optionSelected: { borderColor: Colors.accent, backgroundColor: '#1E2233' },
  pressed: { opacity: 0.85 },
  optionHead: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two + 2 },
  optionTitle: { flex: 1, fontFamily: Fonts.heading, fontSize: 18, lineHeight: 24 },
  badge: {
    fontFamily: Fonts.bodyBold,
    fontSize: 11,
    lineHeight: 14,
    letterSpacing: 0.66,
    textTransform: 'uppercase',
    color: Colors.accent,
    backgroundColor: `${Colors.accent}1F`,
    paddingHorizontal: Spacing.two,
    paddingVertical: Spacing.one,
    borderRadius: Radius.pill,
    overflow: 'hidden',
  },
  body: { fontFamily: Fonts.body, fontSize: 14, lineHeight: 20, color: Colors.textSecondary },
  radio: {
    width: 20,
    height: 20,
    borderRadius: Radius.pill,
    borderWidth: 2,
    borderColor: '#3A3F57',
    alignItems: 'center',
    justifyContent: 'center',
  },
  radioOn: { borderColor: Colors.accent },
  radioDot: { width: 10, height: 10, borderRadius: Radius.pill, backgroundColor: Colors.accent },
  stats: { flexDirection: 'row', gap: Spacing.two },
  stat: {
    flex: 1,
    gap: 2,
    padding: 10,
    borderRadius: Radius.md - 2,
    backgroundColor: Colors.background,
  },
  statValue: { fontFamily: Fonts.pixel, fontSize: 28, lineHeight: 30 },
  statLabel: { fontFamily: Fonts.body, fontSize: 12, lineHeight: 16, color: Colors.textMuted },
});
