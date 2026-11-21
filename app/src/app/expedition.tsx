// The send sheet: pick a fireteam from the bench for one board offer, watch the odds
// change as you do, and send them off. Opened from the Expeditions tab.
//
// The top is the destination's scene (components/expedition-scene.tsx), the same one
// the board card shows. Picked companions stand at the start of the trail with the
// odds hanging in the sky above them. Send is pinned to the bottom.
import * as Haptics from 'expo-haptics';
import { router, useLocalSearchParams } from 'expo-router';
import { Fragment, useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import Animated, { FadeIn } from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Companion } from '@/components/companion';
import { DifficultyPips, KindIcon } from '@/components/expedition-cards';
import { SceneSky, TrailDots } from '@/components/expedition-scene';
import { FriendshipOddsRow, pairNames, percent } from '@/components/friendship';
import { RaidBench, RaidEncounterTiles, RaidHeader, RaidRoster } from '@/components/raid-send';
import { ThemedText } from '@/components/themed-text';
import { TrinketOddsRow } from '@/components/trinket-ability';
import { Card } from '@/components/ui/card';
import { PillButton } from '@/components/ui/pill-button';
import { PixelHeart } from '@/components/ui/pixel-heart';
import { PixelIcon } from '@/components/ui/pixel-icon';
import { PixelPerk } from '@/components/ui/pixel-perk';
import { SectionHeader } from '@/components/ui/section-header';
import { Colors, Radius, Spacing } from '@/constants/theme';
import { useApiData } from '@/hooks/use-api-data';
import {
  api,
  type ChancePart,
  type CompanionData,
  type CompanionsResponse,
  type ExpeditionOffer,
  type ExpeditionPreview,
  type ExpeditionsResponse,
  type Friendship,
  type RaidOffer,
} from '@/lib/api';
import { RAID_SLOT, isAway, isGeneralist, kindColor, wholePercents } from '@/lib/expeditions';
import { timeUntil } from '@/lib/format';

const STAGE_HEIGHT = 190;
// A spot on the trail: room for a 64px sprite standing on it
const SPOT = 64;
const EMPTY_SPOT = 46;

const formatHours = (h: number) => `${Math.round(h * 10) / 10}h`;

async function fetchData(): Promise<{ board: ExpeditionsResponse; companions: CompanionsResponse }> {
  const [board, companions] = await Promise.all([api.expeditions(), api.companions()]);
  return { board, companions };
}

export default function SendExpeditionScreen() {
  const { slot: slotParam } = useLocalSearchParams<{ slot: string }>();
  const slot = Number(slotParam);
  const data = useApiData(fetchData);
  const insets = useSafeAreaInsets();
  const [team, setTeam] = useState<string[]>([]);
  const [odds, setOdds] = useState<ExpeditionPreview | null>(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isRaid = slot === RAID_SLOT;
  const raidOffer: RaidOffer | undefined = isRaid ? (data.data?.board.raid?.offer ?? undefined) : undefined;
  const offer: ExpeditionOffer | undefined = isRaid
    ? raidOffer && !raidOffer.sent
      ? raidOffer
      : undefined
    : data.data?.board.offers.find((o) => o.slot === slot);
  const companions = data.data?.companions;

  // Ask the server for the odds whenever the fireteam changes - it owns the formula, so
  // the number here is exactly what sending would roll against
  const teamKey = team.join(',');
  useEffect(() => {
    if (!team.length) return;
    let stale = false;
    api
      .previewExpedition(slot, team)
      .then((result) => !stale && setOdds(result))
      .catch((e) => !stale && setOdds({ chance: null, problem: String(e?.message ?? e), friends: [] }));
    return () => {
      stale = true;
    };
  }, [slot, teamKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const activeId = companions?.active?.companion_id ?? null;
  // Everyone unlocked except the one with you; specialists first. Away ones stay listed
  // (greyed) so it's clear why they can't come.
  const candidates = (companions?.companions ?? [])
    .filter((c) => c.unlocked && c.id !== activeId)
    .sort(
      (a, b) =>
        Number(offer?.specialists.includes(b.id)) - Number(offer?.specialists.includes(a.id)),
    );

  const toggle = (companion: CompanionData) => {
    if (team.includes(companion.id)) {
      setTeam(team.filter((id) => id !== companion.id));
      Haptics.selectionAsync();
    } else if (offer && team.length < offer.fireteam) {
      setTeam([...team, companion.id]);
      Haptics.selectionAsync();
    } else {
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Warning);
    }
  };

  const send = async () => {
    setSending(true);
    setError(null);
    try {
      await api.sendExpedition(slot, team);
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
      router.back();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setSending(false);
    }
  };

  const byId = new Map(companions?.companions.map((c) => [c.id, c]) ?? []);
  const names = new Map(companions?.companions.map((c) => [c.id, c.name]) ?? []);
  const withYou = activeId ? byId.get(activeId) : undefined;
  const picked = team.flatMap((id) => byId.get(id) ?? []);
  // An empty fireteam has no odds - ignore whatever the last preview said
  const chance = team.length ? odds?.chance : null;
  const problem = team.length && chance == null ? odds?.problem : null;
  const friendsPicked =
    chance == null ? [] : (odds?.friends ?? []).filter((f) => f.tier && f.counts !== false);
  const trinketsPicked = chance == null ? [] : (odds?.trinkets ?? []);
  const spriteFor = (companionId: string, trinketId: string) => {
    const display = byId.get(companionId)?.display;
    return [display?.right, display?.left].find((t) => t?.id === trinketId) ?? null;
  };
  const hours = chance != null && odds?.hours != null ? odds.hours : offer?.hours;
  const shortened = offer != null && hours != null && hours < offer.hours;

  // On the bench: is it friends (a tier or better) with someone already picked?
  // Their closest such friendship, so you can see who'd go well together.
  const friendWith = (id: string): { friendship: Friendship; name: string } | null => {
    if (team.includes(id)) return null;
    const best = (data.data?.board.friendships ?? [])
      .filter((f) => f.tier && f.companion_ids.includes(id))
      .filter((f) => f.companion_ids.some((other) => other !== id && team.includes(other)))
      .sort((a, b) => b.trips - a.trips)[0];
    if (!best) return null;
    const other = best.companion_ids.find((c) => c !== id) ?? id;
    return { friendship: best, name: names.get(other) ?? other };
  };

  const color = offer ? kindColor(offer.kind) : Colors.arc;
  const trinketColor =
    trinketsPicked.find((t) => t.ability.effect === 'success')?.color ?? Colors.accent;
  const avgBond =
    chance == null ? null : (odds?.breakdown?.find((p) => p.kind === 'fireteam')?.avg_bond ?? null);
  // The raid gets its own layout (components/raid-send.tsx); the rest is shared
  const raid = isRaid && offer && raidOffer ? raidOffer : null;
  const raidLeft = data.data?.board.raid ? timeUntil(data.data.board.raid.week_end) : '';

  // A spot on the trail: the companion standing there (tap to remove), or an empty one
  const spot = (i: number) => {
    const member = picked[i];
    return (
      <Pressable
        key={member?.id ?? `empty-${i}`}
        onPress={() => member && toggle(member)}
        disabled={!member}
        accessibilityRole="button"
        accessibilityLabel={member ? `Remove ${member.name}` : 'Empty spot'}
        style={({ pressed }) => [styles.spot, pressed && styles.pressed]}>
        {member ? (
          <Animated.View entering={FadeIn.duration(200)}>
            <Companion
              companion={member}
              variant={member.variants.find((v) => v.id === member.look)}
              scale={1}
            />
          </Animated.View>
        ) : (
          <View style={[styles.emptySpot, { borderColor: `${color}99`, backgroundColor: `${color}0D` }]}>
            <ThemedText type="pixel" themeColor="textMuted">
              +
            </ThemedText>
          </View>
        )}
      </Pressable>
    );
  };

  return (
    <View style={styles.container}>
      <ScrollView contentContainerStyle={styles.content} showsVerticalScrollIndicator={false}>
        {raid ? (
          <RaidHeader offer={raid} timeLeft={raidLeft} onClose={() => router.back()} />
        ) : (
          <View style={styles.header}>
            <ThemedText type="subtitle" style={styles.headerTitle}>
              Send a fireteam
            </ThemedText>
            <PillButton label="Cancel" onPress={() => router.back()} variant="ghost" small />
          </View>
        )}

        {data.loading && <ActivityIndicator color={Colors.textSecondary} />}
        {data.error && (
          <ThemedText type="small" themeColor="danger">
            {data.error}
          </ThemedText>
        )}
        {data.data && !offer && (
          <ThemedText type="small" themeColor="textSecondary">
            {isRaid
              ? "This week's raid isn't open - the next one arrives at the weekly reset."
              : "That expedition isn't on the board any more - a new board arrives at the daily reset."}
          </ThemedText>
        )}

        {offer && companions && raid && (
          <>
            <RaidEncounterTiles offer={raid} />
            <RaidRoster
              size={offer.fireteam}
              picked={picked}
              specialists={offer.specialists}
              chance={chance ?? null}
              parts={chance != null ? (odds?.breakdown ?? []) : []}
              avgBond={avgBond}
              trinketColor={trinketColor}
              onRemove={toggle}
            />
            {problem && (
              <ThemedText type="small" themeColor="danger">
                {problem}
              </ThemedText>
            )}
            {friendsPicked.length + trinketsPicked.length > 0 && (
              <View style={styles.extras}>
                {friendsPicked.map((f) => (
                  <FriendshipOddsRow
                    key={f.companion_ids.join('+')}
                    names={pairNames(f, team, names)}
                    friendship={f}
                  />
                ))}
                {trinketsPicked.map((t) => (
                  <TrinketOddsRow
                    key={t.trinket_id}
                    carried={t}
                    sprite={spriteFor(t.companion_id, t.trinket_id)}
                    companionName={names.get(t.companion_id) ?? t.companion_id}
                  />
                ))}
              </View>
            )}
            <RaidBench
              candidates={candidates.filter((c) => !team.includes(c.id))}
              specialists={offer.specialists}
              withYou={withYou}
              onAdd={toggle}
            />
          </>
        )}

        {offer && companions && !raid && (
          <>
            <Card style={styles.offerCard}>
              <SceneSky color={color} height={STAGE_HEIGHT}>
                <View style={styles.stageOdds}>
                  <ThemedText
                    type="pixelLarge"
                    themeColor={
                      chance != null ? (chance >= 0.75 ? 'accent' : 'text') : 'textMuted'
                    }>
                    {chance != null
                      ? percent(chance)
                      : team.length
                        ? '--'
                        : percent(offer.base_success)}
                  </ThemedText>
                  <ThemedText type="small" themeColor="textSecondary">
                    {chance != null ? 'chance they clear it' : team.length ? "can't go yet" : 'base odds'}
                  </ThemedText>
                </View>
                <View style={styles.stagePips}>
                  <DifficultyPips baseSuccess={offer.base_success} color={color} />
                </View>

                <View style={styles.stageFloor}>
                  {Array.from({ length: offer.fireteam }, (_, i) => spot(i))}
                  <TrailDots color={color} />
                  <KindIcon kind={offer.kind} scale={4} />
                </View>
              </SceneSky>

              <View style={styles.offerBody}>
                <View style={styles.offerInfo}>
                  <View style={styles.titleBlock}>
                    <ThemedText type="heading" numberOfLines={1}>
                      {offer.activity}
                    </ThemedText>
                    <ThemedText type="small" themeColor="textMuted" numberOfLines={1}>
                      {[offer.type_name, offer.location].filter(Boolean).join(' · ')}
                    </ThemedText>
                  </View>
                  <View style={styles.terms}>
                    <View style={styles.reward}>
                      <PixelHeart fill={1} scale={2} />
                      <ThemedText type="pixel" themeColor="bond">
                        +{offer.bond_xp}
                      </ThemedText>
                      {offer.fireteam > 1 && (
                        <ThemedText type="small" themeColor="textSecondary">
                          each
                        </ThemedText>
                      )}
                    </View>
                    <ThemedText type="small" themeColor="textMuted">
                      less if they wipe
                    </ThemedText>
                  </View>
                </View>

                {chance != null && (odds?.breakdown?.length ?? 0) > 1 && (
                  <OddsBreakdown
                    parts={odds!.breakdown!}
                    chance={chance}
                    trinketColor={trinketColor}
                  />
                )}

                {problem && (
                  <ThemedText type="small" themeColor="danger">
                    {problem}
                  </ThemedText>
                )}

                {friendsPicked.length > 0 && (
                  <View style={styles.extras}>
                    {friendsPicked.map((f) => (
                      <FriendshipOddsRow
                        key={f.companion_ids.join('+')}
                        names={pairNames(f, team, names)}
                        friendship={f}
                      />
                    ))}
                  </View>
                )}

                {trinketsPicked.length > 0 && (
                  <View style={styles.extras}>
                    {trinketsPicked.map((t) => (
                      <TrinketOddsRow
                        key={t.trinket_id}
                        carried={t}
                        sprite={spriteFor(t.companion_id, t.trinket_id)}
                        companionName={names.get(t.companion_id) ?? t.companion_id}
                      />
                    ))}
                  </View>
                )}
              </View>
            </Card>

            <SectionHeader
              plain
              title="Bench"
              right={
                <ThemedText type="small" themeColor="textMuted">
                  Tap to add or remove
                </ThemedText>
              }
            />
            {candidates.length === 0 ? (
              <ThemedText type="small" themeColor="textSecondary">
                Nobody&apos;s on the bench - everyone else is still locked. The companion with you
                stays with you.
              </ThemedText>
            ) : (
              <View style={styles.grid}>
                {candidates.map((companion) => (
                  <BenchCell
                    key={companion.id}
                    companion={companion}
                    picked={team.includes(companion.id)}
                    // Here generalists count too - they really do raise the odds
                    specialty={
                      !offer.specialists.includes(companion.id)
                        ? null
                        : isGeneralist(companion)
                          ? 'All-rounder'
                          : 'Specialty'
                    }
                    friendWith={friendWith(companion.id)}
                    onPress={() => toggle(companion)}
                  />
                ))}
                {withYou && <WithYouCell companion={withYou} />}
              </View>
            )}
          </>
        )}
      </ScrollView>

      {offer && companions && (
        <View style={[styles.bottom, { paddingBottom: insets.bottom + Spacing.three }]}>
          {error && (
            <ThemedText type="small" themeColor="danger" style={styles.center}>
              {error}
            </ThemedText>
          )}
          <PillButton
            label={picked.length ? 'Send fireteam' : 'Pick who goes'}
            onPress={send}
            busy={sending}
            disabled={!team.length || chance == null}
          />
          <ThemedText type="small" themeColor="textMuted" style={styles.center}>
            {raid && (
              <ThemedText type="smallBold" themeColor="bond">
                +{offer.bond_xp} Bond
              </ThemedText>
            )}
            {raid ? ' each on a clear · away ' : 'Away '}
            {/* A trinket shortened the trip: the old length, crossed out */}
            {shortened && (
              <ThemedText type="small" themeColor="textMuted" style={styles.struck}>
                {formatHours(offer.hours)}
              </ThemedText>
            )}
            {shortened ? ' ' : ''}
            {formatHours(hours ?? offer.hours)}
            {raid ? '' : ', sooner if you play'}
          </ThemedText>
        </View>
      )}
    </View>
  );
}

const PART_LABELS: Record<ChancePart['kind'], string> = {
  base: 'base',
  fireteam: 'fireteam',
  specialty: 'specialty',
  friends: 'friends',
  trinkets: 'trinkets',
  cap: 'cap',
};

// "fireteam (avg Bond 6)": the team's Bond scales the fireteam bonus, so say whose
function partLabel(part: ChancePart): string {
  if (part.kind === 'fireteam' && part.avg_bond != null) {
    return `fireteam (avg Bond ${Math.round(part.avg_bond)})`;
  }
  return PART_LABELS[part.kind];
}

// "50% base · +8% fireteam (avg Bond 6)": the odds piece by piece, each bonus in the
// color of what gave it. The server sends the pieces (they add up to the chance it
// rolls against), so nothing here redoes the formula.
function OddsBreakdown({
  parts,
  chance,
  trinketColor,
}: {
  parts: ChancePart[];
  chance: number;
  trinketColor: string;
}) {
  const colors: Record<ChancePart['kind'], string> = {
    base: Colors.textSecondary,
    fireteam: Colors.arc,
    specialty: Colors.arc,
    friends: Colors.arc,
    trinkets: trinketColor,
    cap: Colors.textMuted,
  };
  const whole = wholePercents(
    parts.map((p) => p.amount),
    chance,
  );
  // A piece that rounds to nothing isn't worth a mention (the base always is)
  const shown = parts
    .map((part, i) => ({ part, value: whole[i] }))
    .filter(({ part, value }) => part.kind === 'base' || value !== 0);

  return (
    <ThemedText
      type="small"
      themeColor="textMuted"
      accessibilityLabel={`Odds: ${shown
        .map(({ part, value }) => `${value} percent ${partLabel(part)}`)
        .join(', ')}`}>
      {shown.map(({ part, value }, i) => (
        <Fragment key={part.kind}>
          {i > 0 && ' · '}
          <ThemedText type="pixel" style={{ color: colors[part.kind] }}>
            {part.kind === 'base' ? '' : value > 0 ? '+' : '−'}
            {Math.abs(value)}%
          </ThemedText>{' '}
          {partLabel(part)}
        </Fragment>
      ))}
    </ThemedText>
  );
}

function BenchCell({
  companion,
  picked,
  specialty,
  friendWith,
  onPress,
}: {
  companion: CompanionData;
  picked: boolean;
  specialty: 'Specialty' | 'All-rounder' | null;
  // Friends with someone already picked - shown instead of the specialty / Bond
  friendWith: { friendship: Friendship; name: string } | null;
  onPress: () => void;
}) {
  const away = isAway(companion);
  return (
    <Pressable
      onPress={onPress}
      disabled={away}
      accessibilityRole="checkbox"
      accessibilityState={{ checked: picked, disabled: away }}
      accessibilityLabel={`${companion.name}${specialty ? `, ${specialty}` : ''}${
        friendWith ? `, ${friendWith.friendship.tier} with ${friendWith.name}` : ''
      }${away ? ', away' : ''}`}
      style={({ pressed }) => [styles.cell, pressed && styles.pressed]}>
      <Card style={[styles.cellCard, (picked || away) && styles.dimmed]}>
        <Companion
          companion={companion}
          variant={companion.variants.find((v) => v.id === companion.look)}
          scale={1}
        />
        <ThemedText type="smallBold" numberOfLines={1}>
          {companion.name}
        </ThemedText>
        <View style={styles.cellNote}>
          {picked ? (
            <ThemedText type="label" themeColor="arc">
              In fireteam
            </ThemedText>
          ) : away ? (
            <ThemedText type="small" themeColor="textMuted">
              Back in {timeUntil(companion.away_until!)}
            </ThemedText>
          ) : friendWith ? (
            <View style={styles.friendChip}>
              <PixelIcon name="link" color={Colors.arc} scale={2} />
              <ThemedText type="label" themeColor="arc" style={styles.center}>
                {friendWith.friendship.tier} with {friendWith.name}
              </ThemedText>
            </View>
          ) : specialty ? (
            <View style={styles.inline}>
              <PixelPerk color={Colors.arc} />
              <ThemedText
                type="label"
                themeColor="arc"
                numberOfLines={1}
                adjustsFontSizeToFit
                minimumFontScale={0.75}
                style={styles.shrink}>
                {specialty}
              </ThemedText>
            </View>
          ) : (
            <View style={styles.inline}>
              <PixelHeart fill={1} scale={2} />
              <ThemedText type="pixel" themeColor="bond">
                {companion.bond.level}
              </ThemedText>
            </View>
          )}
        </View>
      </Card>
    </Pressable>
  );
}

function WithYouCell({ companion }: { companion: CompanionData }) {
  return (
    <View
      style={styles.cell}
      accessible
      accessibilityLabel={`${companion.name}, with you, so staying home`}>
      <View style={[styles.cellCard, styles.withYou]}>
        <View style={styles.dimmed}>
          <Companion
            companion={companion}
            variant={companion.variants.find((v) => v.id === companion.look)}
            scale={1}
          />
        </View>
        <ThemedText type="smallBold" themeColor="textSecondary" numberOfLines={1}>
          {companion.name}
        </ThemedText>
        <View style={styles.cellNote}>
          <ThemedText type="small" themeColor="textMuted">
            with you
          </ThemedText>
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: Colors.background },
  content: {
    gap: Spacing.three,
    padding: Spacing.three,
    paddingTop: Spacing.four,
    paddingBottom: Spacing.four,
  },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  headerTitle: { flex: 1 },
  center: { textAlign: 'center' },

  offerCard: { padding: 0, gap: 0, overflow: 'hidden' },
  stageOdds: { position: 'absolute', top: Spacing.three - 2, left: Spacing.three, gap: 2 },
  stagePips: { position: 'absolute', top: Spacing.three + 2, right: Spacing.three },
  stageFloor: {
    position: 'absolute',
    left: Spacing.three,
    right: Spacing.three,
    bottom: Spacing.three - 2,
    flexDirection: 'row',
    alignItems: 'flex-end',
    gap: Spacing.one,
  },
  spot: { width: SPOT, height: SPOT, alignItems: 'center', justifyContent: 'flex-end' },
  emptySpot: {
    width: EMPTY_SPOT,
    height: EMPTY_SPOT,
    marginBottom: Spacing.one,
    borderRadius: Radius.sm + 2,
    borderWidth: 1,
    borderStyle: 'dashed',
    alignItems: 'center',
    justifyContent: 'center',
  },
  offerBody: { padding: Spacing.three, paddingTop: Spacing.two + 2, gap: Spacing.three - 4 },
  offerInfo: { flexDirection: 'row', alignItems: 'flex-start', gap: Spacing.three - 4 },
  titleBlock: { flex: 1, gap: 2 },
  terms: { alignItems: 'flex-end', gap: 2 },
  reward: { flexDirection: 'row', alignItems: 'center', gap: Spacing.one + 2 },
  extras: { gap: Spacing.one + 2 },

  // Three across, so two companions don't leave half the row empty
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.two + 2 },
  cell: { width: '31%' },
  cellCard: { alignItems: 'center', gap: Spacing.one, paddingVertical: Spacing.two, paddingHorizontal: Spacing.one + 2 },
  // One line's height either way, so every cell is the same size
  cellNote: { minHeight: 22, alignItems: 'center', justifyContent: 'center' },
  withYou: {
    borderRadius: Radius.lg,
    borderWidth: 1,
    borderStyle: 'dashed',
    borderColor: Colors.border,
  },
  dimmed: { opacity: 0.45 },
  friendChip: { alignItems: 'center', gap: 4 },
  inline: { flexDirection: 'row', alignItems: 'center', gap: Spacing.one + 2, maxWidth: '100%' },
  shrink: { flexShrink: 1 },
  pressed: { opacity: 0.7 },

  bottom: {
    gap: Spacing.two,
    paddingHorizontal: Spacing.three,
    paddingTop: Spacing.three - 4,
    borderTopWidth: 1,
    borderTopColor: Colors.border,
    backgroundColor: Colors.background,
  },
  struck: { textDecorationLine: 'line-through' },
});
