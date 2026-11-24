// Shared bits of the first-launch flow (src/app/sign-in.tsx, src/app/onboarding/).
import type { ReactNode } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import welcomeChicken from '@/assets/welcome-chicken.json';
import { Companion } from '@/components/companion';
import { NightSky } from '@/components/night-sky';
import { ThemedText } from '@/components/themed-text';
import { Colors, Radius, Spacing } from '@/constants/theme';
import type { CompanionData } from '@/lib/api';

// Chicken's frames, bundled: the welcome screen shows it before there's a session to
// fetch companions with. Regenerate from content/companions/chicken if the sprite changes.
export const CHICKEN = {
  ...welcomeChicken,
  id: 'chicken',
  name: 'Chicken',
} as unknown as CompanionData;

// A page of the flow: night sky behind, scrolling content, and the buttons pinned to the
// bottom so the next step is always in the same place
export function OnboardingPage({ children, footer }: { children: ReactNode; footer: ReactNode }) {
  return (
    <View style={styles.page}>
      <NightSky bright={false} />
      <SafeAreaView style={styles.safeArea}>
        <ScrollView contentContainerStyle={styles.content} showsVerticalScrollIndicator={false}>
          {children}
        </ScrollView>
        <View style={styles.footer}>{footer}</View>
      </SafeAreaView>
    </View>
  );
}

// The companion saying something, bubble above its head
export function Speaking({
  line,
  companion = CHICKEN,
  scale,
  flip = false,
}: {
  line: string | null;
  companion?: CompanionData;
  scale?: number;
  flip?: boolean;
}) {
  return (
    <View style={styles.speaking}>
      <View style={[styles.bubble, !line && styles.hidden]} accessibilityLiveRegion="polite">
        <ThemedText type="smallBold" style={styles.bubbleText}>
          {line ?? ' '}
        </ThemedText>
      </View>
      <View style={[styles.tail, !line && styles.hidden]} />
      <View style={flip && styles.flipped}>
        <Companion companion={companion} scale={scale} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  page: { flex: 1, backgroundColor: Colors.background },
  safeArea: { flex: 1, paddingHorizontal: Spacing.four },
  content: { flexGrow: 1, gap: Spacing.four, paddingTop: Spacing.five, paddingBottom: Spacing.four },
  footer: { gap: Spacing.three, paddingTop: Spacing.two, paddingBottom: Spacing.three },
  speaking: { alignItems: 'center' },
  bubble: {
    backgroundColor: Colors.text,
    borderRadius: Radius.md + 2,
    paddingHorizontal: 14,
    paddingVertical: Spacing.two,
    maxWidth: 280,
  },
  bubbleText: { color: Colors.background, textAlign: 'center' },
  tail: {
    width: 0,
    height: 0,
    borderLeftWidth: 7,
    borderRightWidth: 7,
    borderTopWidth: 8,
    borderLeftColor: 'transparent',
    borderRightColor: 'transparent',
    borderTopColor: Colors.text,
    marginBottom: -Spacing.two,
  },
  hidden: { opacity: 0 },
  flipped: { transform: [{ scaleX: -1 }] },
});
