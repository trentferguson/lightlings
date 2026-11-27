// Step 3: the two progressions, once. Level vs Bond is the least obvious part of the app.
import { router, useLocalSearchParams } from 'expo-router';
import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';
import Svg, { Circle, Path } from 'react-native-svg';

import { OnboardingPage } from '@/components/onboarding';
import { ThemedText } from '@/components/themed-text';
import { PillButton } from '@/components/ui/pill-button';
import { PixelHeart } from '@/components/ui/pixel-heart';
import { Colors, Fonts, Radius, Spacing } from '@/constants/theme';

// Pictures, not your real numbers: a level part-way along, and Bond just begun
const SAMPLE_LEVEL_PROGRESS = 0.62;
const SAMPLE_HEARTS = [1, 0, 0, 0, 0];

export default function ProgressScreen() {
  const { mode, level } = useLocalSearchParams<{ mode: string; level: string }>();

  return (
    <OnboardingPage
      footer={
        <PillButton
          label="Got it"
          onPress={() => router.push({ pathname: '/onboarding/companion', params: { mode, level } })}
        />
      }>
      <View style={styles.heading}>
        <ThemedText type="subtitle">Two ways to grow</ThemedText>
        <ThemedText themeColor="textSecondary">
          You level up. Your companion bonds with you. Each comes from a different kind of play.
        </ThemedText>
      </View>

      <View style={styles.cards}>
        <Explainer
          badge={
            <View style={styles.level}>
              <ThemedText style={styles.levelText}>{`LV ${level ?? 1}`}</ThemedText>
            </View>
          }
          title="Your level"
          extra={
            <View style={styles.track}>
              <View style={[styles.fill, { width: `${SAMPLE_LEVEL_PROGRESS * 100}%` }]} />
            </View>
          }>
          Comes from your checklist. Every dungeon, exotic mission and lost sector you clear for
          the first time earns XP. New companions and habitats unlock as you level.
        </Explainer>

        <Explainer
          badge={
            <View style={styles.hearts} accessible accessibilityLabel="Bond: 1 of 5 hearts">
              {SAMPLE_HEARTS.map((fill, i) => (
                <PixelHeart key={i} fill={fill} scale={3} />
              ))}
            </View>
          }
          title="Bond">
          Grows between you and your companion. Every run you play with them equipped earns
          Bond, repeats too. Bond unlocks new looks and traits.
        </Explainer>

        <View style={styles.note}>
          <Svg width={18} height={18} viewBox="0 0 24 24" fill="none" stroke={Colors.arc}
            strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" style={styles.noteIcon}>
            <Circle cx={12} cy={12} r={9} />
            <Path d="M12 11v5" />
            <Path d="M12 7.5v.5" />
          </Svg>
          <ThemedText style={styles.noteText}>
            {mode === 'fresh'
              ? "Runs from before today don't count for either. Your companion wasn't there yet!"
              : "Runs from before today don't earn Bond. Your companion wasn't there yet! They " +
                'still count toward your level.'}
          </ThemedText>
        </View>
      </View>
    </OnboardingPage>
  );
}

function Explainer({
  badge,
  title,
  extra,
  children,
}: {
  badge: ReactNode;
  title: string;
  extra?: ReactNode;
  children: string;
}) {
  return (
    <View style={styles.card}>
      <View style={styles.cardHead}>
        {badge}
        <ThemedText style={styles.cardTitle}>{title}</ThemedText>
      </View>
      {extra}
      <ThemedText style={styles.cardBody}>{children}</ThemedText>
    </View>
  );
}

const styles = StyleSheet.create({
  heading: { gap: Spacing.two },
  cards: { gap: 14 },
  card: {
    gap: Spacing.three - 4,
    padding: 18,
    borderRadius: Radius.lg,
    borderWidth: 1,
    borderColor: Colors.border,
    backgroundColor: Colors.backgroundElement,
  },
  cardHead: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two + 2 },
  cardTitle: { fontFamily: Fonts.heading, fontSize: 18, lineHeight: 24 },
  cardBody: { fontFamily: Fonts.body, fontSize: 14, lineHeight: 21, color: Colors.textSecondary },
  level: {
    backgroundColor: Colors.accent,
    borderRadius: Radius.sm - 2,
    paddingHorizontal: Spacing.two,
    paddingTop: 3,
    paddingBottom: 1,
  },
  levelText: { fontFamily: Fonts.pixel, fontSize: 24, lineHeight: 24, color: Colors.onAccent },
  track: {
    height: 6,
    borderRadius: 3,
    backgroundColor: Colors.backgroundSelected,
    overflow: 'hidden',
  },
  fill: { height: '100%', borderRadius: 3, backgroundColor: Colors.accent },
  hearts: { flexDirection: 'row', gap: 3 },
  note: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: Spacing.three - 4,
    paddingVertical: 14,
    paddingHorizontal: Spacing.three,
    borderRadius: Radius.md,
    backgroundColor: `${Colors.arc}14`,
  },
  noteIcon: { marginTop: 1 },
  noteText: { flex: 1, fontFamily: Fonts.body, fontSize: 13, lineHeight: 19.5, color: Colors.text },
});
