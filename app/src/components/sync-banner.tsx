// A banner on Home while syncing is stuck: Bungie down, or Bungie wanting you to sign in
// again. Everything already synced still works, so it's a note, not a blocking screen.
// The server says which (summary.sync_problem) and drops it once a sync succeeds.
import { SymbolView, type SymbolViewProps } from 'expo-symbols';
import { StyleSheet, View } from 'react-native';
import Animated, { FadeIn } from 'react-native-reanimated';

import { ThemedText } from '@/components/themed-text';
import { PillButton } from '@/components/ui/pill-button';
import { Colors, Fonts, Radius, Spacing } from '@/constants/theme';
import type { SyncProblem } from '@/lib/api';
import { timeAgo } from '@/lib/format';

type Props = {
  problem: SyncProblem;
  lastSynced: string | null;
  // Hosted: sign in again from here. Self-host has no app sign-in.
  hosted: boolean;
  signingIn: boolean;
  onSignIn: () => void;
};

export function SyncBanner({ problem, lastSynced, hosted, signingIn, onSignIn }: Props) {
  const reauth = problem === 'reauth';
  const tint = reauth ? Colors.arc : Colors.accent;
  const since = lastSynced ? `Last synced ${timeAgo(lastSynced)}. ` : '';
  const { title, body, symbol } = reauth
    ? {
        title: 'Bungie wants you to sign in again',
        body: hosted
          ? 'Your companion and progress are safe. New runs show up once you do.'
          : 'Your progress is safe. Run python -m lightlings auth on your server.',
        symbol: { ios: 'lock.fill', android: 'lock', web: 'lock' } as SymbolViewProps['name'],
      }
    : {
        title:
          problem === 'maintenance' ? 'Bungie is down for maintenance' : "Bungie isn't answering",
        body: `${since}We'll sync on our own once it's back.`,
        symbol: (problem === 'maintenance'
          ? { ios: 'wrench.and.screwdriver.fill', android: 'build', web: 'build' }
          : { ios: 'wifi.exclamationmark', android: 'wifi_off', web: 'wifi_off' }) as SymbolViewProps['name'],
      };

  return (
    <Animated.View
      entering={FadeIn.duration(200)}
      accessibilityRole="alert"
      style={[styles.banner, { backgroundColor: `${tint}14`, borderColor: `${tint}40` }]}>
      <View style={styles.row}>
        <SymbolView name={symbol} size={18} weight="semibold" tintColor={tint} style={styles.icon} />
        <View style={styles.text}>
          <ThemedText style={styles.title}>{title}</ThemedText>
          <ThemedText style={styles.body}>{body}</ThemedText>
        </View>
      </View>
      {reauth && hosted && (
        <PillButton
          label="Sign in with Bungie"
          onPress={onSignIn}
          busy={signingIn}
          color={Colors.arc}
          textColor={Colors.onArc}
          small
        />
      )}
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  banner: {
    gap: Spacing.three - 4,
    padding: 14,
    borderRadius: Radius.md + 2,
    borderWidth: 1,
  },
  row: { flexDirection: 'row', alignItems: 'flex-start', gap: Spacing.three - 4 },
  icon: { marginTop: 1 },
  text: { flex: 1, gap: 3 },
  title: { fontFamily: Fonts.bodyBold, fontSize: 14, lineHeight: 19 },
  body: { fontFamily: Fonts.body, fontSize: 13, lineHeight: 19, color: Colors.textSecondary },
});
