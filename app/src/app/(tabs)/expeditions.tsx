// Expeditions: benched companions go on runs of their own. Fireteams that are
// out (or back with a report) on top, today's board underneath. Sending happens
// on the send sheet (app/expedition.tsx).
import * as Haptics from '@/lib/haptics';
import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { ActivityIndicator } from 'react-native';

import { ExpeditionCard, OfferCard, ReportCard } from '@/components/expedition-cards';
import { RaidStrip } from '@/components/raid';
import { ThemedText } from '@/components/themed-text';
import { Card } from '@/components/ui/card';
import { Screen } from '@/components/ui/screen';
import { ScreenTitle } from '@/components/ui/screen-title';
import { SectionHeader } from '@/components/ui/section-header';
import { Colors } from '@/constants/theme';
import { useApiData } from '@/hooks/use-api-data';
import {
  api,
  type BondUp,
  type CompanionsResponse,
  type Expedition,
  type ExpeditionsResponse,
  type Friendship,
} from '@/lib/api';
import { requestCelebrationCheck } from '@/lib/celebration-events';
import { RAID_SLOT, benchOf } from '@/lib/expeditions';
import { timeUntil } from '@/lib/format';

type Data = { board: ExpeditionsResponse; companions: CompanionsResponse };

// Module-level so useApiData gets a stable fetcher. Companions come along for
// sprites, names, and who's on the bench.
async function fetchData(): Promise<Data> {
  const [board, companions] = await Promise.all([api.expeditions(), api.companions()]);
  return { board, companions };
}

export default function ExpeditionsScreen() {
  const data = useApiData(fetchData);
  const [now, setNow] = useState(() => new Date());
  const [collectingId, setCollectingId] = useState<number | null>(null);
  const [report, setReport] = useState<{
    expedition: Expedition;
    friendshipUps: Friendship[];
    bondUps: BondUp[];
  } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const tick = setInterval(() => setNow(new Date()), 30_000);
    return () => clearInterval(tick);
  }, []);

  // When the next fireteam is due home, refetch so its report can be read
  const nextReturn = data.data?.board.expeditions
    .filter((e) => e.status === 'away')
    .map((e) => new Date(e.returns_at).getTime())
    .sort((a, b) => a - b)[0];
  useEffect(() => {
    if (!nextReturn) return;
    const t = setTimeout(() => {
      setNow(new Date());
      data.reloadQuietly();
    }, Math.max(0, nextReturn - Date.now()) + 2000);
    return () => clearTimeout(t);
  }, [nextReturn]); // eslint-disable-line react-hooks/exhaustive-deps

  const collect = async (expedition: Expedition) => {
    setCollectingId(expedition.id);
    setError(null);
    try {
      const result = await api.collectExpedition(expedition.id);
      Haptics.notificationAsync(
        result.expedition.success
          ? Haptics.NotificationFeedbackType.Success
          : Haptics.NotificationFeedbackType.Warning,
      );
      setReport({
        expedition: result.expedition,
        friendshipUps: result.friendship_ups ?? [],
        bondUps: result.bond_ups ?? [],
      });
      await data.reloadQuietly();
      requestCelebrationCheck();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setCollectingId(null);
    }
  };

  const board = data.data?.board;
  const companions = data.data?.companions;
  const byId = new Map(companions?.companions.map((c) => [c.id, c]) ?? []);
  const teamOf = (ids: string[]) => ids.flatMap((id) => byId.get(id) ?? []);
  const bench = companions ? benchOf(companions, now) : [];
  // Back with a report first, then whoever's due home soonest
  const out = [...(board?.expeditions ?? [])].sort(
    (a, b) =>
      Number(b.status === 'returned') - Number(a.status === 'returned') ||
      Date.parse(a.returns_at) - Date.parse(b.returns_at),
  );
  // Sent offers already show up as fireteams, so the board keeps only what's left
  const open = board?.offers.filter((o) => !o.sent) ?? [];
  const unlocked = companions?.companions.filter((c) => c.unlocked) ?? [];
  const nextCompanion = companions?.companions.find((c) => !c.unlocked);

  return (
    <Screen refreshing={data.refreshing} onRefresh={data.reload}>
      <ScreenTitle title="Expeditions" />

      {data.loading && <ActivityIndicator color={Colors.textSecondary} />}
      {(data.error || error) && (
        <ThemedText type="small" themeColor="danger">
          {data.error ?? error}
        </ThemedText>
      )}

      {report && (
        <ReportCard
          expedition={report.expedition}
          team={teamOf(report.expedition.companion_ids)}
          friendshipUps={report.friendshipUps}
          bondUps={report.bondUps}
          onDismiss={() => setReport(null)}
        />
      )}

      {companions && unlocked.length < 2 && (
        <Card>
          <ThemedText type="small" themeColor="textSecondary">
            Expeditions need a companion on the bench - someone who isn&apos;t with you.
            {nextCompanion
              ? ` Your next companion joins at level ${nextCompanion.unlock_level}.`
              : ''}
          </ThemedText>
        </Card>
      )}

      {/* Weekly, so it only needs to be seen, not big - its detail is on the send sheet */}
      {board?.raid && (
        <>
          <SectionHeader
            plain
            title="Weekly Raid"
            right={
              board.raid.status !== 'locked' &&
              board.raid.offer && (
                <ThemedText type="small" themeColor="textMuted">
                  Resets in {timeUntil(board.raid.week_end, now)}
                </ThemedText>
              )
            }
          />
          <RaidStrip
            raid={board.raid}
            now={now}
            onPress={() =>
              router.push({ pathname: '/expedition', params: { slot: String(RAID_SLOT) } })
            }
          />
        </>
      )}

      {out.length > 0 && (
        <>
          <SectionHeader plain title="Fireteams" />
          {out.map((expedition) => (
            <ExpeditionCard
              key={expedition.id}
              expedition={expedition}
              team={teamOf(expedition.companion_ids)}
              now={now}
              collecting={collectingId === expedition.id}
              onCollect={() => collect(expedition)}
            />
          ))}
        </>
      )}

      {board && (
        <>
          <SectionHeader
            plain
            title="Today's Board"
            right={
              <ThemedText type="small" themeColor="textMuted">
                New in {timeUntil(board.day_end, now)}
              </ThemedText>
            }
          />
          {board.offers.length === 0 ? (
            <Card>
              <ThemedText type="small" themeColor="textSecondary">
                Nowhere to send them yet. Clear a lost sector, mission, exotic mission or
                dungeon, and it shows up here from the next daily reset.
              </ThemedText>
            </Card>
          ) : open.length === 0 ? (
            <Card>
              <ThemedText type="small" themeColor="textSecondary">
                Everything on today&apos;s board is out. A new board arrives in{' '}
                {timeUntil(board.day_end, now)}.
              </ThemedText>
            </Card>
          ) : (
            open.map((offer) => (
              <OfferCard
                key={offer.slot}
                offer={offer}
                benched={bench}
                onPress={() =>
                  router.push({ pathname: '/expedition', params: { slot: String(offer.slot) } })
                }
              />
            ))
          )}
        </>
      )}
    </Screen>
  );
}
