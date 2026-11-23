import * as Haptics from 'expo-haptics';
import { useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  RefreshControl,
  ScrollView,
  StyleSheet,
  View,
} from 'react-native';
import Animated, { FadeIn, FadeOut } from 'react-native-reanimated';
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';

import { BountiesCard } from '@/components/bounties-card';
import { CompanionHero } from '@/components/companion-hero';
import { CompanionSheet } from '@/components/companion-sheet';
import { FALLBACK_HABITAT } from '@/components/habitat-scene';
import { PlayerBanner } from '@/components/player-banner';
import { ThemedText } from '@/components/themed-text';
import { ThemedView } from '@/components/themed-view';
import { Card } from '@/components/ui/card';
import { PixelDiamond } from '@/components/ui/pixel-diamond';
import { isPixelIcon, PixelIcon } from '@/components/ui/pixel-icon';
import { SectionHeader } from '@/components/ui/section-header';
import { variantColor } from '@/components/ui/tag';
import { BottomTabInset, Colors, Spacing } from '@/constants/theme';
import { useApiData } from '@/hooks/use-api-data';
import { deleteAccount, signOut } from '@/lib/auth';
import { runSync } from '@/lib/sync';
import { useAuthStatus } from '@/lib/session';
import { WishCard } from '@/components/wish-card';
import {
  api,
  ApiError,
  type Bounty,
  type ClaimResponse,
  type CompanionData,
  type CompanionsResponse,
  type FeedItem,
} from '@/lib/api';
import { requestCelebrationCheck } from '@/lib/celebration-events';
import { shortDate, variantLabel } from '@/lib/format';

export default function HomeScreen() {
  const auth = useAuthStatus();
  // The safe area only covers the top, so the tab bar's room includes the home indicator
  const bottomInset = useSafeAreaInsets().bottom;
  const summary = useApiData(api.summary);
  const [syncing, setSyncing] = useState(false);
  const [syncMessage, setSyncMessage] = useState<{ text: string; error: boolean } | null>(null);
  const companions = useApiData(api.companions);
  const bounties = useApiData(api.bounties);
  const runs = useApiData(api.recentRuns);
  const wish = useApiData(api.wish);
  const [celebrate, setCelebrate] = useState(0);
  const [picking, setPicking] = useState(false);
  const [claimingId, setClaimingId] = useState<string | null>(null);
  const [granting, setGranting] = useState(false);
  const [bondMessage, setBondMessage] = useState<{
    text: string;
    error: boolean;
    from: 'bounty' | 'wish';
  } | null>(null);

  // The Bond message is a moment, not a fixture - it fades after a few seconds (errors
  // linger a little longer so there's time to read them)
  useEffect(() => {
    if (!bondMessage) return;
    const t = setTimeout(() => setBondMessage(null), bondMessage.error ? 6000 : 3500);
    return () => clearTimeout(t);
  }, [bondMessage]);

  // Shared by bounty claims and wish grants: celebrate, then say what was earned
  const awardBond = (result: ClaimResponse, from: 'bounty' | 'wish') => {
    const name = active?.companion.name ?? 'Your companion';
    const leveled = result.bond_after.level > result.bond_before.level;
    Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
    setCelebrate((n) => n + 1);
    setBondMessage({
      text: leveled
        ? `${name} reached Bond ${result.bond_after.level}!`
        : `+${result.bond_xp} Bond for ${name}`,
      error: false,
      from,
    });
  };

  const claim = async (bounty: Bounty) => {
    setClaimingId(bounty.id);
    setBondMessage(null);
    try {
      awardBond(await api.claimBounty(bounty.id), 'bounty');
      await Promise.all([bounties.reloadQuietly(), companions.reloadQuietly()]);
      requestCelebrationCheck();
    } catch (e) {
      setBondMessage({ text: e instanceof Error ? e.message : String(e), error: true, from: 'bounty' });
    } finally {
      setClaimingId(null);
    }
  };

  const grantWish = async () => {
    setGranting(true);
    setBondMessage(null);
    try {
      awardBond(await api.grantWish(), 'wish');
      await Promise.all([wish.reloadQuietly(), companions.reloadQuietly()]);
      requestCelebrationCheck();
    } catch (e) {
      setBondMessage({ text: e instanceof Error ? e.message : String(e), error: true, from: 'wish' });
    } finally {
      setGranting(false);
    }
  };

  const sync = async () => {
    setSyncing(true);
    setSyncMessage(null);
    const reauthText =
      auth === 'signed-in'
        ? 'Your Bungie login expired - sign out and sign in again'
        : 'Bungie login expired - re-run auth on the server';
    try {
      const run = await runSync((progress) => {
        if (progress.activities_added > 0) {
          setSyncMessage({ text: `Syncing… ${progress.activities_added} activities so far`, error: false });
        }
      });
      if (run.status === 'error') {
        setSyncMessage({
          text:
            run.error_code === 'bungie_reauth_required'
              ? reauthText
              : run.error_code === 'bungie_error'
                ? "Bungie didn't answer - it might be down for maintenance"
                : 'Sync failed - try again in a bit',
          error: true,
        });
      } else {
        const count = run.completions_added;
        setSyncMessage({
          text: count ? `${count} new completion${count === 1 ? '' : 's'}!` : 'Up to date',
          error: false,
        });
      }
    } catch (e) {
      const reauth = e instanceof ApiError && e.code === 'bungie_reauth_required';
      setSyncMessage({
        text: reauth ? reauthText : e instanceof Error ? e.message : String(e),
        error: true,
      });
    } finally {
      // Reload even if the sync failed - the data may have changed another way (e.g. a
      // simulated run in demo mode, where sync is disabled). New runs move bounty progress
      // and Bond, not just the level and feed.
      await Promise.all([
        summary.reloadQuietly(),
        bounties.reloadQuietly(),
        companions.reloadQuietly(),
        runs.reloadQuietly(),
        wish.reloadQuietly(),
      ]);
      setSyncing(false);
      requestCelebrationCheck();
    }
  };

  const data = summary.data;
  const active = resolveActive(companions.data);

  return (
    <ThemedView style={styles.container}>
      <SafeAreaView style={styles.safeArea} edges={['top']}>
        <ScrollView
          contentContainerStyle={[styles.content, { paddingBottom: styles.content.paddingBottom + bottomInset }]}
          showsVerticalScrollIndicator={false}
          // Pull to refresh runs a real sync, not just a reload
          refreshControl={
            <RefreshControl refreshing={syncing} onRefresh={sync} tintColor={Colors.textSecondary} />
          }>
          <PlayerBanner
            name={data?.account_name?.split('#')[0] ?? 'Guardian'}
            title={data?.title}
            lastSynced={data?.last_synced_at ?? null}
            level={data?.level}
            syncing={syncing}
            onSync={sync}
          />
          {syncMessage && (
            <ThemedText
              type="small"
              themeColor={syncMessage.error ? 'danger' : 'textSecondary'}
              style={styles.center}>
              {syncMessage.text}
            </ThemedText>
          )}

          {summary.loading && <ActivityIndicator color={Colors.textSecondary} />}
          {summary.error && !data && <ErrorCard message={summary.error} />}

          {data && (
            <>
              {active && (
                <CompanionHero
                  companion={active.companion}
                  variant={active.variant}
                  celebrate={celebrate}
                  recent={data.recent}
                  runs={runs.data ?? []}
                  wish={wish.data?.wish ?? null}
                  habitat={active.habitat}
                  friendAway={friendAway(active.companion, companions.data?.companions ?? [])}
                  onSwap={() => setPicking(true)}
                />
              )}

              <CompanionSheet
                visible={picking}
                companions={companions.data?.companions ?? []}
                activeId={companions.data?.active?.companion_id ?? null}
                onClose={() => setPicking(false)}
                onSwapped={() => {
                  companions.reloadQuietly();
                  wish.reloadQuietly();
                }}
              />

              {/* Stays up after the day's last wish - it shows the finished constellation */}
              {active && wish.data && (
                <WishCard
                  state={wish.data}
                  companion={active.companion}
                  granting={granting}
                  onGrant={grantWish}
                />
              )}
              {bondMessage?.from === 'wish' && <BondMessage {...bondMessage} />}

              {bounties.data && bounties.data.bounties.length > 0 && (
                <BountiesCard data={bounties.data} claimingId={claimingId} onClaim={claim} />
              )}
              {bondMessage?.from === 'bounty' && <BondMessage {...bondMessage} />}

              <SectionHeader plain title="Recent" />
              {data.recent.length === 0 ? (
                <Card>
                  <ThemedText type="small" themeColor="textSecondary">
                    Nothing yet - go run a dungeon. Completions from before you started tracking
                    still count toward your level, they just don&apos;t show up here.
                  </ThemedText>
                </Card>
              ) : (
                <Card style={styles.feed}>
                  {data.recent.map((item, i) => (
                    <View key={item.goal_id} style={i > 0 && styles.separated}>
                      <FeedRow item={item} />
                    </View>
                  ))}
                </Card>
              )}
            </>
          )}
          {/* Temporary, until the settings screen exists */}
          {auth === 'signed-in' && (
            <View style={styles.accountLinks}>
              <ThemedText
                type="small"
                themeColor="textMuted"
                onPress={signOut}
                accessibilityRole="button">
                Sign out
              </ThemedText>
              <ThemedText type="small" themeColor="textMuted">
                ·
              </ThemedText>
              <ThemedText
                type="small"
                themeColor="danger"
                onPress={confirmDeleteAccount}
                accessibilityRole="button">
                Delete account
              </ThemedText>
            </View>
          )}
        </ScrollView>
      </SafeAreaView>
    </ThemedView>
  );
}

function resolveActive(data: CompanionsResponse | null) {
  const companion = data?.companions.find((c) => c.id === data.active?.companion_id);
  if (!companion) return null;
  return {
    companion,
    variant: companion.variants.find((v) => v.id === data?.active?.variant_id),
    habitat: data?.habitats?.find((h) => h.id === companion.habitat) ?? FALLBACK_HABITAT,
  };
}

// Its closest expedition friend (Squadmates or better), if they're away on one
// right now - the companion misses them
function friendAway(companion: CompanionData, all: CompanionData[]): string | null {
  const best = companion.friends.find((f) => f.tier);
  const friend = best && all.find((c) => c.id === best.companion_id);
  if (!friend?.away_until || Date.parse(friend.away_until) <= Date.now()) return null;
  return friend.name;
}

// One completion: the activity's own pixel icon, its name, how hard it was and where
// it's from - then what it paid and when, stacked on the right so nothing is cut off
function FeedRow({ item }: { item: FeedItem }) {
  return (
    <View style={styles.feedRow}>
      <View style={styles.feedIcon}>
        {item.kind && isPixelIcon(item.kind) ? (
          <PixelIcon name={item.kind} scale={2} color={Colors.textSecondary} />
        ) : (
          <PixelDiamond size={8} color={Colors.textSecondary} />
        )}
      </View>
      <View style={styles.feedText}>
        <ThemedText type="smallBold" numberOfLines={1}>
          {item.content_name}
        </ThemedText>
        <ThemedText type="small" themeColor="textMuted" numberOfLines={1}>
          {/* Flawless gold, solo cyan - the color is the prestige */}
          <ThemedText type="small" style={{ color: variantColor(item.variant) }}>
            {variantLabel(item.variant)}
          </ThemedText>
          {item.parent_name ? ` · ${item.parent_name}` : ''}
          {item.source === 'manual' ? ' · manual' : ''}
        </ThemedText>
      </View>
      <View style={styles.feedEarned}>
        <ThemedText type="pixel" themeColor="accent">
          +{item.xp}{' '}
          <ThemedText type="label" themeColor="accent">
            XP
          </ThemedText>
        </ThemedText>
        <ThemedText type="small" themeColor="textMuted">
          {shortDate(item.completed_at)}
        </ThemedText>
      </View>
    </View>
  );
}

function BondMessage({ text, error }: { text: string; error: boolean }) {
  return (
    <Animated.View entering={FadeIn.duration(200)} exiting={FadeOut.duration(400)}>
      <ThemedText type="smallBold" themeColor={error ? 'danger' : 'bond'} style={styles.center}>
        {text}
      </ThemedText>
    </Animated.View>
  );
}

function confirmDeleteAccount() {
  Alert.alert(
    'Delete your account?',
    'This deletes your companions, Bond, expeditions, trinkets and checklist ticks for good. ' +
      'Your Destiny data stays with Bungie. To fully disconnect, also remove Lightlings ' +
      'from the authorized apps in your Bungie.net settings.',
    [
      { text: 'Cancel', style: 'cancel' },
      {
        text: 'Delete',
        style: 'destructive',
        onPress: () => {
          deleteAccount().catch(() =>
            Alert.alert("Couldn't delete your account", 'Check your connection and try again.'),
          );
        },
      },
    ],
  );
}

function ErrorCard({ message }: { message: string }) {
  return (
    <Card>
      <ThemedText type="small" themeColor="danger">
        {message}
      </ThemedText>
    </Card>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1 },
  safeArea: { flex: 1, paddingHorizontal: Spacing.three },
  content: {
    gap: Spacing.three,
    paddingTop: Spacing.two,
    paddingBottom: BottomTabInset + Spacing.four,
  },
  center: { textAlign: 'center' },
  accountLinks: { flexDirection: 'row', justifyContent: 'center', gap: Spacing.two },
  feed: { gap: 0, paddingVertical: Spacing.one },
  separated: { borderTopWidth: 1, borderTopColor: Colors.border },
  feedRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.three - 4,
    paddingVertical: Spacing.three - 4,
  },
  feedIcon: { width: 20, alignItems: 'center' },
  feedText: { flex: 1, gap: 2 },
  feedEarned: { alignItems: 'flex-end', gap: 2 },
});
