// Settings, from the gear on Home: account, where your progress starts, sync, and
// (hosted only) signing out or deleting the account.
import Constants from 'expo-constants';
import type { ReactNode } from 'react';
import { useState } from 'react';
import { Alert, Pressable, StyleSheet, View } from 'react-native';

import { DeleteAccountSheet } from '@/components/delete-account-sheet';
import { ThemedText } from '@/components/themed-text';
import { Card } from '@/components/ui/card';
import { GroupLabel } from '@/components/ui/group-label';
import { PillButton } from '@/components/ui/pill-button';
import { Screen } from '@/components/ui/screen';
import { Colors, Radius, Spacing } from '@/constants/theme';
import { useApiData } from '@/hooks/use-api-data';
import { api, ApiError, type HistoryMode, type HistoryView } from '@/lib/api';
import { signOut } from '@/lib/auth';
import { requestCelebrationCheck } from '@/lib/celebration-events';
import { timeAgo } from '@/lib/format';
import { useAuthStatus } from '@/lib/session';
import { runSync } from '@/lib/sync';

export default function SettingsScreen() {
  const hosted = useAuthStatus() === 'signed-in';
  const summary = useApiData(api.summary);
  const history = useApiData(api.history);
  const [syncing, setSyncing] = useState(false);
  const [syncMessage, setSyncMessage] = useState<{ text: string; error: boolean } | null>(null);
  const [switching, setSwitching] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const data = summary.data;
  const mode = history.data?.mode ?? data?.history_mode ?? null;
  const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;

  const sync = async () => {
    setSyncing(true);
    setSyncMessage(null);
    try {
      const run = await runSync();
      setSyncMessage(
        run.status === 'error'
          ? { text: syncErrorText(run.error_code, hosted), error: true }
          : run.completions_added
            ? { text: `${run.completions_added} new completion${run.completions_added === 1 ? '' : 's'}!`, error: false }
            : { text: 'Up to date', error: false },
      );
    } catch (e) {
      const code = e instanceof ApiError ? e.code : undefined;
      setSyncMessage({
        text: code ? syncErrorText(code, hosted) : e instanceof Error ? e.message : String(e),
        error: true,
      });
    } finally {
      await Promise.all([summary.reloadQuietly(), history.reloadQuietly()]);
      setSyncing(false);
      requestCelebrationCheck();
    }
  };

  const switchTo = async (next: HistoryMode) => {
    setSwitching(true);
    try {
      await api.setHistory(next);
      await Promise.all([summary.reloadQuietly(), history.reloadQuietly()]);
      requestCelebrationCheck();
    } catch (e) {
      Alert.alert("Couldn't change that", e instanceof Error ? e.message : String(e));
    } finally {
      setSwitching(false);
    }
  };

  const changeStart = () => {
    if (!history.data?.preview || !mode) return;
    const { title, message, action, next, destructive } = startChange(mode, history.data);
    Alert.alert(title, message, [
      { text: 'Cancel', style: 'cancel' },
      { text: action, style: destructive ? 'destructive' : 'default', onPress: () => switchTo(next) },
    ]);
  };

  return (
    <Screen nativeHeader>
      <ThemedText type="title" style={styles.title}>
        Settings
      </ThemedText>

      <Card style={styles.account}>
        <View style={styles.levelBadge}>
          <ThemedText type="pixel" themeColor="accent">
            {data ? String(data.level.level) : '-'}
          </ThemedText>
        </View>
        <View style={styles.flex}>
          <ThemedText type="smallBold" numberOfLines={1}>
            {data?.account_name ?? 'Guardian'}
          </ThemedText>
          <ThemedText type="small" themeColor="textMuted">
            {hosted ? 'Signed in with Bungie' : 'Your own server'}
          </ThemedText>
        </View>
      </Card>

      <GroupLabel>Progress</GroupLabel>
      <Card style={styles.group}>
        <Row
          title="Starting point"
          detail={
            mode === 'fresh'
              ? 'Only what you do from signing up counts'
              : 'Your Destiny history counts toward your level'
          }
          value={switching ? 'Changing…' : mode === 'fresh' ? 'Fresh' : 'History'}
          onPress={history.data?.preview && !switching ? changeStart : undefined}
        />
        <Divider />
        <Row
          title="Time zone"
          detail={'From your phone, for traits like "runs after 10pm"'}
          value={timezone ? cityOf(timezone) : 'Unknown'}
        />
      </Card>

      <GroupLabel>Sync</GroupLabel>
      <Card style={styles.sync}>
        <View style={styles.row}>
          <View style={styles.flex}>
            <ThemedText>Last synced</ThemedText>
            <ThemedText type="small" themeColor={syncMessage?.error ? 'danger' : 'textMuted'}>
              {syncMessage?.text ?? timeAgo(data?.last_synced_at ?? null)}
            </ThemedText>
          </View>
          <PillButton label="Sync now" variant="ghost" small onPress={sync} busy={syncing} />
        </View>
        <ThemedText type="small" themeColor="textMuted">
          Syncs on its own every 15 minutes while you&apos;re playing, and less often while
          you&apos;re away.
        </ThemedText>
      </Card>

      <GroupLabel>About</GroupLabel>
      <Card style={styles.group}>
        <Row title="Version" value={Constants.expoConfig?.version ?? '-'} />
      </Card>

      {hosted && (
        <View style={styles.signOut}>
          <PillButton label="Sign out" variant="ghost" onPress={signOut} />
          <ThemedText
            type="small"
            themeColor="danger"
            style={styles.delete}
            onPress={() => setDeleting(true)}
            accessibilityRole="button">
            Delete account
          </ThemedText>
        </View>
      )}
      <DeleteAccountSheet visible={deleting} onClose={() => setDeleting(false)} />
    </Screen>
  );
}

function startChange(mode: HistoryMode, view: HistoryView) {
  const preview = view.preview!;
  if (mode === 'full') {
    return {
      title: 'Start fresh?',
      message:
        `Your level goes back to ${preview.fresh.level}, and only what you do from now on ` +
        'counts. Companions and habitats above that level lock again until you earn them ' +
        'back. Bond, expeditions and trinkets stay.',
      action: 'Start fresh',
      next: 'fresh' as const,
      destructive: true,
    };
  }
  return {
    title: 'Bring your history in?',
    message:
      `Everything you've done in Destiny counts, which puts you at level ` +
      `${preview.full.level}. You can switch back later.`,
    action: 'Bring it in',
    next: 'full' as const,
    destructive: false,
  };
}

function syncErrorText(code: string | null | undefined, hosted: boolean): string {
  if (code === 'bungie_reauth_required') {
    return hosted
      ? 'Your Bungie login expired - sign out and sign in again'
      : 'Bungie login expired - re-run auth on the server';
  }
  if (code === 'bungie_error') return "Bungie didn't answer - it might be down for maintenance";
  return 'Sync failed - try again in a bit';
}

// "America/Chicago" -> "Chicago"
function cityOf(zone: string): string {
  return (zone.split('/').pop() ?? zone).replace(/_/g, ' ');
}

function Row({
  title,
  detail,
  value,
  onPress,
}: {
  title: string;
  detail?: string;
  value?: ReactNode;
  onPress?: () => void;
}) {
  const content = (
    <>
      <View style={styles.flex}>
        <ThemedText>{title}</ThemedText>
        {detail && (
          <ThemedText type="small" themeColor="textMuted">
            {detail}
          </ThemedText>
        )}
      </View>
      {value !== undefined && (
        <ThemedText type="small" themeColor="textSecondary">
          {value}
        </ThemedText>
      )}
      {onPress && (
        <ThemedText type="small" themeColor="textMuted">
          ›
        </ThemedText>
      )}
    </>
  );
  if (!onPress) return <View style={styles.row}>{content}</View>;
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      style={({ pressed }) => [styles.row, pressed && styles.pressed]}>
      {content}
    </Pressable>
  );
}

function Divider() {
  return <View style={styles.divider} />;
}

const styles = StyleSheet.create({
  title: { paddingHorizontal: Spacing.one },
  flex: { flex: 1, gap: 2 },
  account: { flexDirection: 'row', alignItems: 'center', gap: Spacing.three - 4 },
  levelBadge: {
    width: 44,
    height: 44,
    borderRadius: Radius.md,
    backgroundColor: `${Colors.accent}1F`,
    alignItems: 'center',
    justifyContent: 'center',
  },
  group: { gap: 0, paddingVertical: Spacing.one },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.two + 2,
    minHeight: 48,
    paddingVertical: Spacing.two,
  },
  pressed: { opacity: 0.6 },
  divider: { height: 1, backgroundColor: Colors.border },
  sync: { gap: Spacing.two },
  signOut: { gap: Spacing.two, marginTop: Spacing.three },
  delete: { textAlign: 'center', paddingVertical: Spacing.three - 4 },
});
