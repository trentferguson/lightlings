// Hosted servers only: the first screen until you've signed in with Bungie. A plain,
// working version to prove the flow; the real welcome/onboarding gets mocked up first.
import * as Haptics from 'expo-haptics';
import { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { NightSky } from '@/components/night-sky';
import { ThemedText } from '@/components/themed-text';
import { PillButton } from '@/components/ui/pill-button';
import { Colors, Spacing } from '@/constants/theme';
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
    <View style={styles.container}>
      <NightSky bright />
      <SafeAreaView style={styles.safeArea}>
        <View style={styles.hero}>
          <ThemedText type="title" style={styles.center}>
            Lightlings
          </ThemedText>
          <ThemedText themeColor="textSecondary" style={styles.center}>
            A little companion for your Destiny 2 adventures.
          </ThemedText>
        </View>

        <View style={styles.actions}>
          {unreachable ? (
            <>
              <ThemedText type="small" themeColor="danger" style={styles.center}>
                {MESSAGES.network}
              </ThemedText>
              <PillButton label="Try again" onPress={retry} busy={busy} />
            </>
          ) : (
            <>
              <PillButton label="Sign in with Bungie" onPress={signIn} busy={busy} />
              {error && (
                <ThemedText type="small" themeColor="danger" style={styles.center}>
                  {error}
                </ThemedText>
              )}
              <ThemedText type="small" themeColor="textMuted" style={styles.center}>
                {"Lightlings reads your Destiny activity to know what you've played. Your " +
                  'Bungie password never reaches us.'}
              </ThemedText>
            </>
          )}
        </View>
      </SafeAreaView>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: Colors.background },
  safeArea: {
    flex: 1,
    justifyContent: 'space-between',
    paddingHorizontal: Spacing.four,
    paddingVertical: Spacing.five,
  },
  hero: { flex: 1, justifyContent: 'center', gap: Spacing.two },
  actions: { gap: Spacing.three },
  center: { textAlign: 'center' },
});
