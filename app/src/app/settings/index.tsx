// Settings, from the gear on Home. Rows marked "Soon" are placeholders for settings
// that don't exist yet - there so they aren't forgotten.
import Constants from 'expo-constants';
import { router } from 'expo-router';
import * as WebBrowser from 'expo-web-browser';
import { useMemo, useState } from 'react';
import { Alert, Pressable, StyleSheet, View } from 'react-native';

import { SettingsGroup, SettingsPage, SettingsRow } from '@/components/settings-ui';
import { ThemedText } from '@/components/themed-text';
import { PillButton } from '@/components/ui/pill-button';
import { Colors, Fonts, Radius, Spacing } from '@/constants/theme';
import { useApiData } from '@/hooks/use-api-data';
import { api, ApiError, type HistoryMode, type HistoryView } from '@/lib/api';
import { requestCelebrationCheck } from '@/lib/celebration-events';
import { setDeviceSetting, useDeviceSetting } from '@/lib/device-settings';
import { timeAgo } from '@/lib/format';
import * as Haptics from '@/lib/haptics';
import { useAuthStatus } from '@/lib/session';
import { runSync } from '@/lib/sync';

const FALLBACK_LINE = 'Fiddling with the knobs?';
const VERSION = Constants.expoConfig?.version ?? '-';
const SITE = 'https://lightlings.app';

export default function SettingsScreen() {
  const hosted = useAuthStatus() === 'signed-in';
  const summary = useApiData(api.summary);
  const history = useApiData(api.history);
  const companions = useApiData(api.companions);
  const [syncing, setSyncing] = useState(false);
  const [syncMessage, setSyncMessage] = useState<{ text: string; error: boolean } | null>(null);
  const [switching, setSwitching] = useState(false);
  const speechBubbles = useDeviceSetting('speechBubbles');
  const haptics = useDeviceSetting('haptics');
  const readableFont = useDeviceSetting('readableFont');
  const celebrating = [
    useDeviceSetting('celebrateLevel'),
    useDeviceSetting('celebrateBond'),
    useDeviceSetting('celebrateSeal'),
  ].filter(Boolean).length;
  // One line per visit, picked when the page opens
  const [seed] = useState(() => Math.random());

  const data = summary.data;
  const mode = history.data?.mode ?? data?.history_mode ?? null;
  const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;

  const watching = useMemo(() => {
    const all = companions.data;
    const companion = all?.companions.find((c) => c.id === all.active?.companion_id);
    if (!companion) return null;
    const lines = companion.lines.settings ?? [];
    return {
      data: companion,
      variant: companion.variants.find((v) => v.id === all?.active?.variant_id),
      line: !speechBubbles ? null : lines.length ? lines[Math.floor(seed * lines.length)] : FALLBACK_LINE,
    };
  }, [companions.data, seed, speechBubbles]);

  const sync = async () => {
    setSyncing(true);
    setSyncMessage(null);
    try {
      const run = await runSync();
      setSyncMessage(
        run.status === 'error'
          ? { text: syncErrorText(run.error_code, hosted), error: true }
          : run.completions_added
            ? {
                text: `${run.completions_added} new completion${run.completions_added === 1 ? '' : 's'}!`,
                error: false,
              }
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
      await Promise.all([summary.reloadQuietly(), history.reloadQuietly(), companions.reloadQuietly()]);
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

  const level = data?.level;
  const progress = level?.xp_for_next_level ? Math.min(1, level.xp_into_level / level.xp_for_next_level) : 0;

  return (
    <SettingsPage back="Home" title="Settings" companion={watching}>
      <Pressable
        onPress={() => router.push('/settings/account')}
        accessibilityRole="button"
        accessibilityLabel={`${data?.account_name ?? 'Your account'}, level ${level?.level ?? ''}. Account settings`}
        style={({ pressed }) => [styles.profile, pressed && styles.profilePressed]}>
        <View style={styles.profileHead}>
          <View style={styles.flex}>
            <ThemedText style={styles.profileName} numberOfLines={1}>
              {data?.account_name?.split('#')[0] ?? 'Guardian'}
            </ThemedText>
            <ThemedText style={styles.profileSub} numberOfLines={1}>
              {data?.title && (
                <ThemedText style={[styles.profileSub, { color: data.title.color }]}>
                  {`${data.title.title} · `}
                </ThemedText>
              )}
              {hosted ? 'Signed in with Bungie' : 'Your own server'}
            </ThemedText>
          </View>
          <View style={styles.level}>
            <ThemedText style={styles.levelText}>{`LV ${level?.level ?? '-'}`}</ThemedText>
          </View>
        </View>
        <View style={styles.track}>
          <View style={[styles.fill, { width: `${progress * 100}%` }]} />
        </View>
        {level && (
          <ThemedText style={styles.profileSub}>
            {`${(level.xp_for_next_level - level.xp_into_level).toLocaleString()} XP to level ${level.level + 1}`}
          </ThemedText>
        )}
      </Pressable>

      <SettingsGroup label="Companions">
        <SettingsRow
          icon={{ symbol: { ios: 'bubble.left.fill', android: 'chat_bubble', web: 'chat_bubble' }, color: Colors.bond }}
          title="Speech bubbles"
          detail={speechBubbles ? 'They comment on your runs' : 'Only when you tap them'}
          toggle={{ value: speechBubbles, onChange: (on) => setDeviceSetting('speechBubbles', on) }}
        />
        <SettingsRow
          icon={{ symbol: { ios: 'waveform', android: 'vibration', web: 'vibration' }, color: Colors.bond }}
          title="Haptics"
          detail="Little taps when things happen"
          toggle={{
            value: haptics,
            onChange: (on) => {
              setDeviceSetting('haptics', on);
              // A tap to show what you just turned on
              Haptics.selectionAsync();
            },
          }}
        />
      </SettingsGroup>

      <SettingsGroup label="Accessibility">
        <SettingsRow
          icon={{ symbol: { ios: 'textformat', android: 'text_fields', web: 'text_fields' }, color: Colors.arc }}
          title="Readable font"
          detail="Swaps the pixel font for a plain one"
          toggle={{ value: readableFont, onChange: (on) => setDeviceSetting('readableFont', on) }}
        />
      </SettingsGroup>

      <SettingsGroup label="Your game">
        <SettingsRow
          icon={{ symbol: { ios: 'chart.bar.fill', android: 'bar_chart', web: 'bar_chart' }, color: Colors.accent }}
          title="Starting point"
          value={switching ? 'Changing…' : mode === 'fresh' ? 'Fresh' : 'History'}
          onPress={history.data?.preview && !switching ? changeStart : undefined}
        />
        <SettingsRow
          icon={{ symbol: { ios: 'party.popper.fill', android: 'celebration', web: 'celebration' }, color: Colors.accent }}
          title="Celebrations"
          value={celebrating === 3 ? 'All' : celebrating === 0 ? 'Off' : 'Some'}
          onPress={() => router.push('/settings/celebrations')}
        />
        <SettingsRow
          icon={{ symbol: { ios: 'clock.fill', android: 'schedule', web: 'schedule' }, color: Colors.void }}
          title="Time zone"
          detail="From your phone"
          value={timezone ? cityOf(timezone) : 'Unknown'}
        />
        <SettingsRow
          icon={{
            symbol: { ios: 'arrow.triangle.2.circlepath', android: 'sync', web: 'sync' },
            color: Colors.arc,
          }}
          title="Sync"
          detail={
            syncMessage && !syncMessage.error
              ? syncMessage.text
              : `Synced ${timeAgo(data?.last_synced_at ?? null)}`
          }
          right={<PillButton label="Sync now" variant="ghost" small onPress={sync} busy={syncing} />}
        />
      </SettingsGroup>
      {syncMessage?.error && (
        <ThemedText type="small" themeColor="danger" style={styles.syncError}>
          {syncMessage.text}
        </ThemedText>
      )}

      <SettingsGroup label="More">
        <SettingsRow
          icon={{ symbol: { ios: 'bell.fill', android: 'notifications', web: 'notifications' }, color: Colors.void }}
          title="Notifications"
          onPress={() => router.push('/settings/notifications')}
        />
        <SettingsRow
          icon={{ symbol: { ios: 'questionmark.circle.fill', android: 'help', web: 'help' }, color: Colors.textSecondary }}
          title="Help & feedback"
          onPress={() => WebBrowser.openBrowserAsync(`${SITE}/support`)}
        />
        <SettingsRow
          icon={{ symbol: { ios: 'lock.shield.fill', android: 'shield', web: 'shield' }, color: Colors.textSecondary }}
          title="Privacy"
          onPress={() => WebBrowser.openBrowserAsync(`${SITE}/privacy`)}
        />
        <SettingsRow
          icon={{ symbol: { ios: 'info.circle.fill', android: 'info', web: 'info' }, color: Colors.textSecondary }}
          title="About"
          value={VERSION}
        />
      </SettingsGroup>

      <ThemedText style={styles.footer}>
        {`Lightlings ${VERSION} · Made for Guardians\nA fan-made app, not affiliated with Bungie\n© Bungie, Inc. All rights reserved. Destiny, the Destiny Logo, Bungie and the Bungie logo are among the trademarks of Bungie, Inc.`}
      </ThemedText>
    </SettingsPage>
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
  if (code === 'bungie_maintenance') return 'Bungie is down for maintenance';
  if (code === 'bungie_error') return "Bungie didn't answer - it might be down for maintenance";
  return 'Sync failed - try again in a bit';
}

// "America/Chicago" -> "Chicago"
function cityOf(zone: string): string {
  return (zone.split('/').pop() ?? zone).replace(/_/g, ' ');
}

const styles = StyleSheet.create({
  flex: { flex: 1, gap: 2 },
  profile: {
    gap: Spacing.two + 2,
    padding: Spacing.three,
    borderRadius: 18,
    backgroundColor: Colors.backgroundElement,
    borderWidth: 1,
    borderColor: Colors.border,
  },
  profilePressed: { backgroundColor: Colors.backgroundSelected },
  profileHead: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two + 2 },
  profileName: { fontFamily: Fonts.heading, fontSize: 20, lineHeight: 26 },
  profileSub: { fontFamily: Fonts.body, fontSize: 13, lineHeight: 18, color: Colors.textMuted },
  level: {
    backgroundColor: Colors.accent,
    borderRadius: Radius.sm - 2,
    paddingHorizontal: Spacing.two,
    paddingTop: 3,
    paddingBottom: 1,
  },
  levelText: { fontFamily: Fonts.pixel, fontSize: 22, lineHeight: 22, color: Colors.onAccent },
  track: { height: 6, borderRadius: 3, backgroundColor: Colors.backgroundSelected, overflow: 'hidden' },
  fill: { height: '100%', borderRadius: 3, backgroundColor: Colors.accent },
  syncError: { marginTop: -14, paddingHorizontal: Spacing.one },
  footer: {
    textAlign: 'center',
    fontFamily: Fonts.body,
    fontSize: 12,
    lineHeight: 16,
    color: Colors.textMuted,
  },
});
