// Full screens the root layout shows instead of the app: the server can't be reached at
// launch, or this version is too old for it. Chicken is the bundled companion, the only
// one we can draw without the server.
import * as Haptics from '@/lib/haptics';
import type { ReactNode } from 'react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { AppState, Linking, StyleSheet, View } from 'react-native';

import { OnboardingPage, Speaking } from '@/components/onboarding';
import { ThemedText } from '@/components/themed-text';
import { PillButton } from '@/components/ui/pill-button';
import { Spacing } from '@/constants/theme';

export function CantReach({ onRetry }: { onRetry: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);

  const retry = useCallback(async () => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    try {
      await onRetry();
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }, [onRetry]);

  // Coming back to the app (after fixing Wi-Fi, say) tries again on its own
  useEffect(() => {
    const sub = AppState.addEventListener('change', (state) => {
      if (state === 'active') retry();
    });
    return () => sub.remove();
  }, [retry]);

  return (
    <Gate
      line="Hello? Anyone out there?"
      title="Can't reach Lightlings"
      body="Check your connection. If it's working, our server might be having a moment."
      footer={
        <PillButton
          label="Try again"
          busy={busy}
          onPress={() => {
            Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);
            retry();
          }}
        />
      }
    />
  );
}

export function UpdateRequired({ url }: { url: string | null }) {
  return (
    <Gate
      line="Ooh, something new!"
      title="Time for an update"
      body={
        url
          ? "This version of Lightlings is too old to talk to the server. Updating takes a moment, and everything's saved."
          : "This version of Lightlings is too old to talk to the server. Update it from TestFlight or the App Store - everything's saved."
      }
      footer={url && <PillButton label="Get the update" onPress={() => Linking.openURL(url)} />}
    />
  );
}

function Gate({
  line,
  title,
  body,
  footer,
}: {
  line: string;
  title: string;
  body: string;
  footer: ReactNode;
}) {
  return (
    <OnboardingPage footer={footer}>
      <View style={styles.middle}>
        <Speaking line={line} />
        <View style={styles.text}>
          <ThemedText type="subtitle" style={styles.center} accessibilityRole="header">
            {title}
          </ThemedText>
          <ThemedText themeColor="textSecondary" style={styles.center}>
            {body}
          </ThemedText>
        </View>
      </View>
    </OnboardingPage>
  );
}

const styles = StyleSheet.create({
  middle: { flex: 1, justifyContent: 'center', gap: Spacing.four },
  text: { gap: Spacing.two },
  center: { textAlign: 'center' },
});
