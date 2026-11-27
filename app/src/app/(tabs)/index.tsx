import * as Haptics from '@/lib/haptics';
import { type Href, router } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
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
import { FloatingReward } from '@/components/floating-reward';
import { FALLBACK_HABITAT } from '@/components/habitat-scene';
import { PlayerBanner } from '@/components/player-banner';
import { SyncBanner } from '@/components/sync-banner';
import { ThemedText } from '@/components/themed-text';
import { ThemedView } from '@/components/themed-view';
import { Card } from '@/components/ui/card';
import { PixelDiamond } from '@/components/ui/pixel-diamond';
import { isPixelIcon, PixelIcon } from '@/components/ui/pixel-icon';
import { SectionHeader } from '@/components/ui/section-header';
import { variantColor } from '@/components/ui/tag';
import { BottomTabInset, Colors, Spacing } from '@/constants/theme';
import { useApiData } from '@/hooks/use-api-data';
import { SignInError, signInWithBungie } from '@/lib/auth';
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

// Sync errors the banner explains, so they don't also get a line of red text
const BANNER_CODES = new Set(['bungie_reauth_required', 'bungie_maintenance', 'bungie_error']);

export default function HomeScreen() {
  const auth = useAuthStatus();
  // The safe area only covers the top, so the tab bar's room includes the home indicator
  const bottomInset = useSafeAreaInsets().bottom;
  const summary = useApiData(api.summary);
  const [syncing, setSyncing] = useState(false);
  const [syncMessage, setSyncMessage] = useState<{ text: string; error: boolean } | null>(null);
  const [signingIn, setSigningIn] = useState(false);
  const companions = useApiData(api.companions);
  const bounties = useApiData(api.bounties);
  const runs = useApiData(api.recentRuns);
  const wish = useApiData(api.wish);
  const [celebrate, setCelebrate] = useState(0);
  const [picking, setPicking] = useState(false);
  const [claimingId, setClaimingId] = useState<string | null>(null);
  const [granting, setGranting] = useState(false);
  const [swapError, setSwapError] = useState<string | null>(null);
  const rewardCount = useRef(0);
  // `id` replays the floating pill for each new reward (a corrected text keeps it)
  const [bondMessage, setBondMessage] = useState<{
    id: number;
    // The badge's short text ("+50 Bond") and the sentence VoiceOver reads
    label: string;
    spoken: string;
    error: boolean;
    from: 'bounty' | 'wish';
  } | null>(null);

  // Same for the sync result ("Up to date", "2 new completions!") once the sync is done;
  // the running "Syncing… 250 activities" stays while it goes
  useEffect(() => {
    if (!syncMessage || syncing) return;
    const t = setTimeout(() => setSyncMessage(null), syncMessage.error ? 6000 : 3500);
    return () => clearTimeout(t);
  }, [syncMessage, syncing]);

  // The Bond message is a moment, not a fixture - it fades after a few seconds (errors
  // linger a little longer so there's time to read them)
  useEffect(() => {
    if (!bondMessage) return;
    const t = setTimeout(() => setBondMessage(null), bondMessage.error ? 6000 : 3500);
    return () => clearTimeout(t);
  }, [bondMessage]);

  const rewardMessage = (name: string, reachedLevel: number | null, xp: number) =>
    reachedLevel
      ? { label: `Bond ${reachedLevel}!`, spoken: `${name} reached Bond ${reachedLevel}!` }
      : { label: `+${xp} Bond`, spoken: `+${xp} Bond for ${name}` };
  const errorMessage = (e: unknown) => {
    const text = e instanceof Error ? e.message : String(e);
    return { label: text, spoken: text, error: true };
  };

  // Bounty claims and wish grants celebrate the moment they're tapped: the Bond they add
  // is known here, so the hop, haptic and message don't wait for the server
  const celebrateReward = (xp: number, from: 'bounty' | 'wish') => {
    const companion = active?.companion;
    const bond = companion?.bond;
    const levelsUp =
      bond != null &&
      bond.xp_for_next_level !== null &&
      bond.xp_into_level + xp >= bond.xp_for_next_level;
    Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
    setCelebrate((n) => n + 1);
    setBondMessage({
      id: ++rewardCount.current,
      ...rewardMessage(companion?.name ?? 'Your companion', levelsUp ? bond.level + 1 : null, xp),
      error: false,
      from,
    });
  };

  // The server's answer: the companion's new Bond straight in, and the message corrected
  // only if it saw something different (a level-up we couldn't foresee)
  const settleReward = (result: ClaimResponse, from: 'bounty' | 'wish') => {
    const name =
      companions.data?.companions.find((c) => c.id === result.companion_id)?.name ??
      'Your companion';
    const leveled = result.bond_after.level > result.bond_before.level;
    const message = rewardMessage(name, leveled ? result.bond_after.level : null, result.bond_xp);
    setBondMessage((m) =>
      m && !m.error && m.from === from && m.label !== message.label ? { ...m, ...message } : m,
    );
    companions.mutate((d) => ({
      ...d,
      companions: d.companions.map((c) =>
        c.id === result.companion_id ? { ...c, bond: result.bond_after } : c,
      ),
    }));
  };

  const claim = async (bounty: Bounty) => {
    setClaimingId(bounty.id);
    celebrateReward(bounty.bond_xp, 'bounty');
    bounties.mutate((d) => ({
      ...d,
      bounties: d.bounties.map((b) => (b.id === bounty.id ? { ...b, claimed: true } : b)),
    }));
    try {
      settleReward(await api.claimBounty(bounty.id), 'bounty');
      requestCelebrationCheck();
    } catch (e) {
      setBondMessage({ id: ++rewardCount.current, ...errorMessage(e), from: 'bounty' });
    } finally {
      setClaimingId(null);
      // Unlocks that follow Bond (skins, traits) and the bounty's real state
      bounties.reloadQuietly();
      companions.reloadQuietly();
    }
  };

  const grantWish = async () => {
    const current = wish.data?.wish;
    if (!current || granting) return;
    setGranting(true);
    celebrateReward(current.bond_xp, 'wish');
    try {
      const result = await api.grantWish();
      settleReward(result, 'wish');
      // The grant already says what the next wish is - no second request for it
      wish.mutate(() => result.next);
      requestCelebrationCheck();
    } catch (e) {
      setBondMessage({ id: ++rewardCount.current, ...errorMessage(e), from: 'wish' });
      wish.reloadQuietly();
    } finally {
      setGranting(false);
      companions.reloadQuietly();
    }
  };

  // The picker closes and the new companion shows at once; the save follows behind
  const swap = (companion: CompanionData) => {
    setSwapError(null);
    companions.mutate((d) => ({
      ...d,
      active: { companion_id: companion.id, variant_id: companion.look },
    }));
    api
      .setActiveCompanion({ companion_id: companion.id })
      .then(
        () => wish.reloadQuietly(),
        (e: unknown) => setSwapError(e instanceof Error ? e.message : String(e)),
      )
      .finally(() => companions.reloadQuietly());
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
        // Bungie down or a dead login: the banner (from the reloaded summary) says it
        setSyncMessage(
          run.error_code && BANNER_CODES.has(run.error_code)
            ? null
            : { text: 'Sync failed - try again in a bit', error: true },
        );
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

  // From the banner: a fresh Bungie sign-in stores new tokens (and clears the server's
  // "needs sign-in" flag), then a sync proves it worked and takes the banner away
  const signInAgain = async () => {
    setSigningIn(true);
    setSyncMessage(null);
    try {
      await signInWithBungie();
      await sync();
    } catch (e) {
      if (!(e instanceof SignInError && e.code === 'cancelled')) {
        setSyncMessage({ text: "Couldn't sign in to Bungie. Try again in a bit.", error: true });
      }
    } finally {
      setSigningIn(false);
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
            // The stack's real URL; generated route types spell it /settings/index
            onSettings={() => router.push('/settings' as Href)}
          />
          {data?.sync_problem && (
            <SyncBanner
              problem={data.sync_problem}
              lastSynced={data.last_synced_at}
              hosted={auth === 'signed-in'}
              signingIn={signingIn}
              onSignIn={signInAgain}
            />
          )}
          {syncMessage && (
            <Animated.View entering={FadeIn.duration(200)} exiting={FadeOut.duration(400)}>
              <ThemedText
                type="small"
                themeColor={syncMessage.error ? 'danger' : 'textSecondary'}
                style={styles.center}>
                {syncMessage.text}
              </ThemedText>
            </Animated.View>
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
                onChoose={swap}
              />
              {swapError && <ErrorCard message={swapError} />}

              {/* Stays up after the day's last wish - it shows the finished constellation */}
              {/* The reward floats over its card instead of taking a line of the page */}
              {active && wish.data && (
                <View>
                  <WishCard
                    state={wish.data}
                    companion={active.companion}
                    granting={granting}
                    onGrant={grantWish}
                  />
                  {bondMessage?.from === 'wish' && (
                    <FloatingReward
                      key={bondMessage.id}
                      label={bondMessage.label}
                      spoken={bondMessage.spoken}
                      error={bondMessage.error}
                    />
                  )}
                </View>
              )}

              {bounties.data && bounties.data.bounties.length > 0 && (
                <View style={styles.bounties}>
                  <BountiesCard data={bounties.data} claimingId={claimingId} onClaim={claim} />
                  {bondMessage?.from === 'bounty' && (
                    <FloatingReward
                      key={bondMessage.id}
                      label={bondMessage.label}
                      spoken={bondMessage.spoken}
                      error={bondMessage.error}
                    />
                  )}
                </View>
              )}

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
  // BountiesCard is a header + card pair; keep the page's gap between them
  bounties: { gap: Spacing.three },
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
