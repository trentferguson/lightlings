// Hosted servers only: the welcome screen, until you've signed in with Bungie. After
// that, onboarding (src/app/onboarding/) takes over. A server that doesn't answer gets
// "Can't reach Lightlings" from the root layout instead.
import * as Haptics from '@/lib/haptics';
import type { ReactNode } from 'react';
import { useState } from 'react';
import { Alert, Platform, Pressable, StyleSheet, View } from 'react-native';

import { OnboardingPage, Speaking } from '@/components/onboarding';
import { ThemedText } from '@/components/themed-text';
import { DiamondCheck } from '@/components/ui/diamond-check';
import { PillButton } from '@/components/ui/pill-button';
import { PixelHeart } from '@/components/ui/pixel-heart';
import { PixelStar } from '@/components/ui/pixel-star';
import { Colors, Radius, Spacing } from '@/constants/theme';
import { SignInError, signInWithBungie, signInWithReviewCode } from '@/lib/auth';
import { useAuthStatus } from '@/lib/session';

const MESSAGES: Record<string, string> = {
  denied: 'Sign-in was cancelled on Bungie.',
  expired: 'That took a little too long. Try again.',
  no_destiny: "That Bungie account doesn't have Destiny 2 yet.",
  bungie: "Bungie didn't answer. It might be down for maintenance, so try again in a bit.",
  network: "Can't reach the Lightlings server.",
  wrong_code: "That review code isn't right.",
  review_off: "Review sign-in isn't turned on right now.",
};
const FALLBACK = 'Something went wrong signing in. Try again.';

export default function SignInScreen() {
  const status = useAuthStatus();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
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

  async function reviewSignIn(code: string | null | undefined) {
    if (!code?.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await signInWithReviewCode(code);
    } catch (err) {
      const errorCode = err instanceof SignInError ? err.code : 'network';
      setError(MESSAGES[errorCode] ?? FALLBACK);
    } finally {
      setBusy(false);
    }
  }

  // A native prompt keeps the keyboard out of this page's layout
  function askForReviewCode() {
    if (Platform.OS === 'web') {
      reviewSignIn(window.prompt('Review code'));
      return;
    }
    Alert.prompt(
      'Review code',
      'For App Review: opens a demo account with sample data.',
      [
        { text: 'Cancel', style: 'cancel' },
        { text: 'Sign in', onPress: (code?: string) => reviewSignIn(code) },
      ],
      'secure-text',
    );
  }

  return (
    <OnboardingPage
      footer={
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
          {/* For Apple's reviewers (the code is in App Review's notes); quiet for everyone else */}
          <Pressable
            onPress={askForReviewCode}
            disabled={busy || finishing}
            hitSlop={8}
            accessibilityRole="button"
            style={({ pressed }) => [styles.reviewLink, pressed && styles.pressed]}>
            <ThemedText type="small" themeColor="textMuted" style={styles.reviewText}>
              Have a review code?
            </ThemedText>
          </Pressable>
        </>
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
  reviewLink: { alignSelf: 'center', paddingVertical: Spacing.one },
  reviewText: { textDecorationLine: 'underline', opacity: 0.7 },
  pressed: { opacity: 0.5 },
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
