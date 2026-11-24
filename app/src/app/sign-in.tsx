// Hosted servers only: the welcome screen, until you've signed in with Bungie. After
// that, onboarding (src/app/onboarding/) takes over.
import * as Haptics from 'expo-haptics';
import type { ReactNode } from 'react';
import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { OnboardingPage, Speaking } from '@/components/onboarding';
import { ThemedText } from '@/components/themed-text';
import { DiamondCheck } from '@/components/ui/diamond-check';
import { PillButton } from '@/components/ui/pill-button';
import { PixelHeart } from '@/components/ui/pixel-heart';
import { PixelStar } from '@/components/ui/pixel-star';
import { Colors, Radius, Spacing } from '@/constants/theme';
import { initAuth, SignInError, signInWithBungie } from '@/lib/auth';
import { useAuthStatus } from '@/lib/session';

const MESSAGES: Record<string, string> = {
  denied: 'Sign-in was cancelled on Bungie.',
  expired: 'That took a little too long. Try again.',
  no_destiny: "That Bungie account doesn't have Destiny 2 yet.",
  bungie: "Bungie didn't answer. It might be down for maintenance, so try again in a bit.",
  network: "Can't reach the Lightlings server.",
};
const FALLBACK = 'Something went wrong signing in. Try again.';

export default function SignInScreen() {
  const status = useAuthStatus();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const unreachable = status === 'unreachable';
  // Signed in, and the app is asking the server whether this is a first launch
  const finishing = status === 'signed-in' || status === 'not-needed';

  async function signIn() {
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);
    setBusy(true);
    setError(null);
    try {
      await signInWithBungie();
    } catch (err) {
      const code = err instanceof SignInError ? err.code : 'network';
      // Closing the sheet yourself isn't an error
      if (code !== 'cancelled') setError(MESSAGES[code] ?? FALLBACK);
    } finally {
      setBusy(false);
    }
  }

  async function retry() {
    setBusy(true);
    await initAuth();
    setBusy(false);
  }

  return (
    <OnboardingPage
      footer={
        unreachable ? (
          <>
            <ThemedText type="small" themeColor="danger" style={styles.center}>
              {MESSAGES.network}
            </ThemedText>
            <PillButton label="Try again" onPress={retry} busy={busy} />
          </>
        ) : (
          <>
            <PillButton label="Sign in with Bungie" onPress={signIn} busy={busy || finishing} />
            {error && (
              <ThemedText type="small" themeColor="danger" style={styles.center}>
                {error}
              </ThemedText>
            )}
            <ThemedText type="small" themeColor="textMuted" style={styles.center}>
              Lightlings only reads your Destiny activity. Your Bungie password never reaches us.
            </ThemedText>
          </>
        )
      }>
      <Speaking line="Oh! A Guardian!" />

      <View style={styles.title}>
        <ThemedText type="title" style={styles.center}>
          Lightlings
        </ThemedText>
        <ThemedText themeColor="textSecondary" style={styles.center}>
          A little companion for your Destiny 2 adventures.
        </ThemedText>
      </View>

      <View style={styles.features}>
        <Feature tint={Colors.accent} icon={<DiamondCheck checked />}>
          Check off dungeons, exotic missions and lost sectors, and level up as you go
        </Feature>
        <Feature tint={Colors.bond} icon={<PixelHeart fill={1} scale={2} />}>
          Your companion grows closer every time you play
        </Feature>
        <Feature tint={Colors.void} icon={<PixelStar scale={2} />}>
          Send them on expeditions and collect trinkets, seals and titles
        </Feature>
      </View>
    </OnboardingPage>
  );
}

function Feature({ tint, icon, children }: { tint: string; icon: ReactNode; children: string }) {
  return (
    <View style={styles.feature}>
      <View style={[styles.featureIcon, { backgroundColor: `${tint}1F` }]}>{icon}</View>
      <ThemedText style={styles.featureText}>{children}</ThemedText>
    </View>
  );
}

const styles = StyleSheet.create({
  center: { textAlign: 'center' },
  title: { gap: Spacing.two },
  features: { gap: Spacing.three - 2 },
  feature: { flexDirection: 'row', alignItems: 'center', gap: Spacing.three - 2 },
  featureIcon: {
    width: 36,
    height: 36,
    borderRadius: Radius.md - 2,
    alignItems: 'center',
    justifyContent: 'center',
  },
  featureText: { flex: 1 },
});
