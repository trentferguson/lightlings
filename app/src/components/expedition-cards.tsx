// The pieces of the Expeditions tab: fireteams that are out (or back), offers on
// today's board, and the report you read when you collect one.
//
// Colors: each destination type has its own (lib/expeditions.ts kindColor). Pink =
// Bond only, arc blue = specialties and fireteams that are out, amber = "ready"
// moments. Loot wears its rarity's color.
import * as Haptics from 'expo-haptics';
import { router } from 'expo-router';
import { type ReactNode, useEffect, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import Animated, {
  Easing,
  FadeIn,
  FadeOut,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withRepeat,
  withTiming,
  ZoomIn,
} from 'react-native-reanimated';

import { MAX_BOND } from '@/components/bond-hearts';
import { Companion } from '@/components/companion';
import { CompanionPortrait } from '@/components/companion-portrait';
import { SceneSky, TrailDots } from '@/components/expedition-scene';
import { FriendshipUp, pairNames } from '@/components/friendship';
import { RaidReport, RaidScene, raidSummary } from '@/components/raid';
import { ThemedText } from '@/components/themed-text';
import { TrinketSprite } from '@/components/trinket-sprite';
import { Card } from '@/components/ui/card';
import { PillButton } from '@/components/ui/pill-button';
import { PixelDiamond } from '@/components/ui/pixel-diamond';
import { PixelEngram } from '@/components/ui/pixel-engram';
import { PixelHeart } from '@/components/ui/pixel-heart';
import { isPixelIcon, PixelIcon } from '@/components/ui/pixel-icon';
import { PixelPerk } from '@/components/ui/pixel-perk';
import { Tag } from '@/components/ui/tag';
import { Colors, Radius, Spacing } from '@/constants/theme';
import type {
  BondUp,
  CompanionData,
  Expedition,
  ExpeditionLoot,
  ExpeditionOffer,
  Friendship,
} from '@/lib/api';
import { difficultyOf, kindColor, MAX_DIFFICULTY, specialistsFor } from '@/lib/expeditions';
import { timeUntil } from '@/lib/format';


export function KindIcon({ kind, scale }: { kind: string; scale: number }) {
  const color = kindColor(kind);
  return isPixelIcon(kind) ? (
    <PixelIcon name={kind} scale={scale} color={color} />
  ) : (
    <PixelDiamond size={4 * scale} color={color} />
  );
}

export function TypeTile({ kind }: { kind: string }) {
  return (
    <View style={[styles.tile, { backgroundColor: `${kindColor(kind)}24` }]}>
      <KindIcon kind={kind} scale={3} />
    </View>
  );
}

export function DifficultyPips({ baseSuccess, color = Colors.accent }: { baseSuccess: number; color?: string }) {
  const level = difficultyOf(baseSuccess);
  return (
    <View
      style={styles.pips}
      accessible
      accessibilityLabel={`Difficulty ${level} of ${MAX_DIFFICULTY}`}>
      {Array.from({ length: MAX_DIFFICULTY }, (_, i) => (
        <PixelDiamond key={i} size={7} color={i < level ? color : Colors.backgroundSelected} />
      ))}
    </View>
  );
}

export function ExpeditionHeader({
  kind,
  title,
  subtitle,
  right,
}: {
  kind: string;
  title: string;
  subtitle: string;
  right?: ReactNode;
}) {
  return (
    <View style={styles.header}>
      <TypeTile kind={kind} />
      <View style={styles.titleBlock}>
        <ThemedText type="heading" numberOfLines={1}>
          {title}
        </ThemedText>
        <ThemedText type="small" themeColor="textMuted" numberOfLines={1}>
          {subtitle}
        </ThemedText>
      </View>
      {right}
    </View>
  );
}

// Empty seats at the start of the trail - where the companions stand on the send screen
function Seats({ count, color }: { count: number; color: string }) {
  return (
    <View
      style={styles.seats}
      accessible
      accessibilityLabel={`Up to ${count} companion${count === 1 ? '' : 's'}`}>
      {Array.from({ length: count }, (_, i) => (
        <View key={i} style={[styles.seat, { borderColor: `${color}B3`, backgroundColor: `${color}12` }]} />
      ))}
    </View>
  );
}

// An engram after the pay: this destination can drop a trinket
function LootHint() {
  return (
    <View accessible accessibilityLabel="Can bring home a trinket">
      <PixelEngram color={Colors.textSecondary} scale={2} />
    </View>
  );
}

function Reward({ bond, each }: { bond: number; each: boolean }) {
  return (
    <View style={styles.reward}>
      <PixelHeart fill={1} scale={2} />
      <ThemedText type="pixel" themeColor="bond">
        +{bond}
      </ThemedText>
      {each && (
        <ThemedText type="small" themeColor="textMuted">
          each
        </ThemedText>
      )}
    </View>
  );
}

export function FireteamSprites({
  team,
  scale = 1,
  celebrate = 0,
  step,
}: {
  team: CompanionData[];
  scale?: number;
  // Bump to make them all hop
  celebrate?: number;
  // Distance from one sprite to the next (default: a tight, overlapping line)
  step?: number;
}) {
  const overlap = step == null ? styles.spriteOverlap : { marginLeft: step - SPRITE * scale };
  return (
    <View style={styles.sprites}>
      {team.map((companion, i) => (
        <View key={companion.id} style={i > 0 && overlap}>
          <Companion
            companion={companion}
            variant={companion.variants.find((v) => v.id === companion.look)}
            scale={scale}
            celebrate={celebrate}
          />
        </View>
      ))}
    </View>
  );
}


export function OfferCard({
  offer,
  benched,
  onPress,
}: {
  offer: ExpeditionOffer;
  benched: CompanionData[];
  onPress: () => void;
}) {
  const specialists = specialistsFor(offer, benched);
  const subtitle = [offer.type_name, offer.location].filter(Boolean).join(' · ');
  const color = kindColor(offer.kind);

  // (Sent offers never get here - they show as fireteams instead)
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={`${offer.type_name}: ${offer.activity}`}
      style={({ pressed }) => pressed && styles.pressed}>
      <Card style={styles.sceneCard}>
        <SceneSky color={color} height={OFFER_SCENE}>
          <View style={styles.scenePips}>
            <DifficultyPips baseSuccess={offer.base_success} color={color} />
          </View>
          <View style={styles.sceneTrail}>
            <Seats count={offer.fireteam} color={color} />
            <TrailDots color={color} />
            <KindIcon kind={offer.kind} scale={3} />
          </View>
        </SceneSky>

        <View style={styles.offerBody}>
          <View style={styles.offerInfo}>
            <View style={styles.titleBlock}>
              <ThemedText type="heading" numberOfLines={1}>
                {offer.activity}
              </ThemedText>
              <ThemedText type="small" themeColor="textMuted" numberOfLines={1}>
                {subtitle}
              </ThemedText>
            </View>
            <View style={styles.offerTerms}>
              <View style={styles.reward}>
                <Reward bond={offer.bond_xp} each={false} />
                {offer.loot_chance > 0 && <LootHint />}
              </View>
              <ThemedText type="small" themeColor="textSecondary">
                {offer.hours}h · {Math.round(offer.base_success * 100)}% odds
              </ThemedText>
            </View>
          </View>

          {/* An extra line only when a real specialist is on the bench */}
          {specialists.length > 0 && (
            <View style={styles.specialty}>
              <PixelPerk color={Colors.arc} />
              <ThemedText type="small" themeColor="arc">
                {specialists.map((c) => c.name).join(' & ')}&apos;s turf
              </ThemedText>
            </View>
          )}
        </View>
      </Card>
    </Pressable>
  );
}


export function ExpeditionCard({
  expedition,
  team,
  now,
  collecting,
  onCollect,
}: {
  expedition: Expedition;
  team: CompanionData[];
  now: Date;
  collecting: boolean;
  onCollect: () => void;
}) {
  // The server decides "returned", but the clock can pass returns_at between fetches -
  // show it as back right away (the screen refetches for the report)
  const back = expedition.status === 'returned' || new Date(expedition.returns_at) <= now;
  const sent = new Date(expedition.sent_at).getTime();
  const total = new Date(expedition.returns_at).getTime() - sent;
  const progress = back ? 1 : total > 0 ? Math.min(1, Math.max(0, (now.getTime() - sent) / total)) : 1;

  return (
    <Card style={[styles.fireteamCard, back && styles.backCard]}>
      <Journey
        kind={expedition.kind}
        team={team}
        progress={progress}
        back={back}
        loot={back ? expedition.loot : null}
      />

      <View style={styles.journeyInfo}>
        <View style={styles.titleBlock}>
          <ThemedText type="heading" numberOfLines={1}>
            {expedition.activity}
          </ThemedText>
          <ThemedText type="small" themeColor="textMuted" numberOfLines={1}>
            {expedition.type_name} ·{' '}
            {team.length > 3 ? `${team.length} companions` : team.map((c) => c.name).join(', ')}
          </ThemedText>
          {!back && expedition.runs_counted > 0 && (
            <ThemedText type="small" themeColor="arc">
              Your {expedition.runs_counted} run{expedition.runs_counted === 1 ? '' : 's'} sped this
              up
            </ThemedText>
          )}
        </View>
        {back ? (
          <PillButton
            label="Read report"
            onPress={onCollect}
            busy={collecting}
            disabled={expedition.status !== 'returned'}
            small
          />
        ) : (
          <View style={styles.stat}>
            <PixelIcon name="hourglass" scale={2} color={Colors.arc} />
            <ThemedText type="pixel" themeColor="text">
              {timeUntil(expedition.returns_at, now)}
            </ThemedText>
          </View>
        )}
      </View>
    </Card>
  );
}

// A board offer's strip of sky: just tall enough for the seats, trail and pips
const OFFER_SCENE = 76;
const SCENE_HEIGHT = 96;
const SPRITE = 64;
// Sprites in a fireteam overlap by this much as they walk in a little line
const SPRITE_STEP = SPRITE - 24;
const TRAIL_Y = 14; // trail sits this far above the scene's bottom
const DOT_GAP = 10;
const EDGE = Spacing.three;
const DESTINATION = 18; // the type icon at scale 2 (9 cells)

// The journey: a strip of night sky with a dotted trail, the destination's icon at the
// far end, and the fireteam partway along it - how far they've walked IS the progress.
// Back home, they've arrived and hop.
function Journey({
  kind,
  team,
  progress,
  back,
  loot,
}: {
  kind: string;
  team: CompanionData[];
  progress: number;
  back: boolean;
  loot: ExpeditionLoot | null;
}) {
  const [width, setWidth] = useState(0);
  const reduceMotion = useReducedMotion();
  const color = kindColor(kind);
  const step = spriteStep(team.length, width, back);
  const groupWidth = SPRITE + step * Math.max(0, team.length - 1);
  // Walk from the left edge until the leader's toes reach the destination
  const travel = Math.max(0, width - EDGE * 2 - DESTINATION - groupWidth + 12);
  const left = useSharedValue<number>(EDGE);

  useEffect(() => {
    if (!width) return;
    const target = EDGE + travel * progress;
    left.value = reduceMotion ? target : withTiming(target, { duration: 900 });
  }, [width, travel, progress, reduceMotion]); // eslint-disable-line react-hooks/exhaustive-deps
  const walkStyle = useAnimatedStyle(() => ({ left: left.value }));

  const trailStart = EDGE + SPRITE / 2;
  const trailEnd = width - EDGE - DESTINATION - 6;
  const reached = EDGE + travel * progress + groupWidth / 2;
  const dots =
    width > 0
      ? Array.from({ length: Math.max(0, Math.floor((trailEnd - trailStart) / DOT_GAP)) }, (_, i) => {
          const x = trailStart + i * DOT_GAP;
          return { x, lit: x <= reached };
        })
      : [];

  return (
    <SceneSky color={color} height={SCENE_HEIGHT} onLayout={(e) => setWidth(e.nativeEvent.layout.width)}>
      {dots.map(({ x, lit }) => (
        <View
          key={x}
          style={[styles.trailDot, { left: x, backgroundColor: lit ? color : `${color}33` }]}
        />
      ))}

      <View style={styles.destination}>
        <KindIcon kind={kind} scale={2} />
      </View>

      <Animated.View style={[styles.walkers, walkStyle]} pointerEvents="none">
        <FireteamSprites team={team} celebrate={back ? 1 : 0} step={step} />
      </Animated.View>

      {back && <Tag label="Back!" color={Colors.accent} style={styles.backTag} />}
      {loot && (
        <View
          style={styles.sceneEngram}
          accessible
          accessibilityLabel={`Brought home ${withArticle(loot.rarity_name)} engram`}>
          <FloatingEngram color={loot.color} scale={2} />
        </View>
      )}
    </SceneSky>
  );
}

// A big fireteam (a raid) spreads out along the trail instead of piling up: as wide as
// leaves room to walk, or the whole trail once they're back
function spriteStep(count: number, width: number, back: boolean): number {
  if (count <= 3 || !width) return SPRITE_STEP;
  const trail = width - EDGE * 2 - DESTINATION;
  const room = trail * (back ? 1 : 0.7) - SPRITE;
  return Math.max(SPRITE_STEP, Math.min(SPRITE - 8, Math.floor(room / (count - 1))));
}

// "an Exotic", "a Rare"
function withArticle(word: string): string {
  return `${/^[aeiou]/i.test(word) ? 'an' : 'a'} ${word}`;
}

function FloatingEngram({ color, scale }: { color: string; scale: number }) {
  const reduceMotion = useReducedMotion();
  const t = useSharedValue(0);
  useEffect(() => {
    if (reduceMotion) return;
    t.value = withRepeat(withTiming(1, { duration: 1100, easing: Easing.inOut(Easing.sin) }), -1, true);
  }, [reduceMotion]); // eslint-disable-line react-hooks/exhaustive-deps
  const style = useAnimatedStyle(() => ({ transform: [{ translateY: -3 * t.value }] }));
  const size = 9 * scale;
  return (
    <View style={{ width: size * 2.4, height: size * 2.4, alignItems: 'center', justifyContent: 'center' }}>
      <View
        style={[
          StyleSheet.absoluteFill,
          { experimental_backgroundImage: `radial-gradient(circle at 50% 50%, ${color}55 0%, ${color}00 65%)` },
        ]}
      />
      <Animated.View style={style}>
        <PixelEngram color={color} scale={scale} />
      </Animated.View>
    </View>
  );
}

// The decrypt: the engram glows for a moment (tap to skip), then becomes the
// trinket. Played once, when the report opens.
const DECRYPT_MS = 1300;

function LootReveal({ loot }: { loot: ExpeditionLoot }) {
  const reduceMotion = useReducedMotion();
  const trinket = loot.trinket;
  const [revealed, setRevealed] = useState(reduceMotion);

  const reveal = () => {
    if (revealed) return;
    setRevealed(true);
    Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
  };
  useEffect(() => {
    const t = setTimeout(reveal, DECRYPT_MS);
    return () => clearTimeout(t);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  if (!trinket) return null;
  return (
    <Pressable
      onPress={reveal}
      disabled={revealed}
      accessibilityRole={revealed ? undefined : 'button'}
      accessibilityLabel={revealed ? undefined : 'Decrypt the engram'}
      style={[styles.loot, { borderColor: `${loot.color}55`, backgroundColor: `${loot.color}10` }]}>
      <View style={styles.lootArt}>
        {revealed ? (
          <Animated.View entering={ZoomIn.duration(350)}>
            <TrinketSprite trinket={trinket} scale={3} />
          </Animated.View>
        ) : (
          <Animated.View exiting={FadeOut.duration(150)}>
            <FloatingEngram color={loot.color} scale={3} />
          </Animated.View>
        )}
      </View>
      <View style={styles.lootText}>
        {revealed ? (
          <Animated.View entering={FadeIn.duration(300)} style={styles.lootLines}>
            <ThemedText type="heading" style={{ color: loot.color }}>
              {trinket.name}
            </ThemedText>
            <ThemedText type="small" themeColor="textSecondary">
              {loot.rarity_name} · found by {loot.finder}
            </ThemedText>
            <Pressable onPress={() => router.push('/trinkets')} hitSlop={8} accessibilityRole="link">
              <ThemedText type="small" themeColor="arc">
                See it in Collections
              </ThemedText>
            </Pressable>
          </Animated.View>
        ) : (
          <ThemedText type="small" themeColor="textSecondary">
            {loot.finder} brought home {withArticle(loot.rarity_name)} engram. Decrypting...
          </ThemedText>
        )}
      </View>
    </Pressable>
  );
}


// Who on the fireteam levelled up, in one block - the report shows it instead of a popup
// per companion
function BondUps({ ups, team }: { ups: BondUp[]; team: CompanionData[] }) {
  const byId = new Map(team.map((c) => [c.id, c]));
  return (
    <View style={styles.bondUps}>
      <View style={styles.bondUpsTitle}>
        <PixelHeart fill={1} scale={2} />
        <ThemedText type="smallBold" themeColor="bond">
          Bond up
        </ThemedText>
      </View>
      {ups.map((up) => {
        const companion = byId.get(up.companion_id);
        const colors = up.variants_unlocked;
        // Wearing the color it just unlocked, like the Bond-up popup did
        const look = colors[0]?.id ?? companion?.look;
        return (
          <View key={up.companion_id} style={styles.bondUpRow}>
            <View style={styles.bondUpPortrait}>
              {companion && (
                <CompanionPortrait
                  companion={companion}
                  variant={companion.variants.find((v) => v.id === look)}
                  size={28}
                />
              )}
            </View>
            <View style={styles.grow}>
              <View style={styles.bondUpLine}>
                <ThemedText type="smallBold" style={styles.grow} numberOfLines={1}>
                  {up.companion_name} · Bond {up.to_level}
                </ThemedText>
                <View
                  style={styles.bondUpHearts}
                  accessible
                  accessibilityLabel={`Bond level ${up.to_level} of ${MAX_BOND}`}>
                  {Array.from({ length: MAX_BOND }, (_, i) => (
                    <PixelHeart key={i} fill={i < up.to_level ? 1 : 0} scale={1} />
                  ))}
                </View>
              </View>
              {colors.length > 0 && (
                <ThemedText type="small" themeColor="textSecondary">
                  {colors.length > 1 ? 'New colors: ' : 'New color: '}
                  <ThemedText type="smallBold">{colors.map((c) => c.name).join(', ')}</ThemedText>
                </ThemedText>
              )}
            </View>
          </View>
        );
      })}
    </View>
  );
}

export function ReportCard({
  expedition,
  team,
  friendshipUps = [],
  bondUps = [],
  onDismiss,
}: {
  expedition: Expedition;
  team: CompanionData[];
  friendshipUps?: Friendship[];
  bondUps?: BondUp[];
  onDismiss: () => void;
}) {
  const names = new Map(team.map((c) => [c.id, c.name]));
  const success = !!expedition.success;
  const raid = expedition.raid;
  const story = expedition.report ?? [];
  return (
    <Animated.View entering={FadeIn.duration(250)} exiting={FadeOut.duration(200)}>
      <Card style={[styles.card, styles.reportCard]}>
        <ThemedText type="label" themeColor="accent">
          {raid ? 'Raid report' : 'Expedition report'}
        </ThemedText>
        <ExpeditionHeader
          kind={expedition.kind}
          title={expedition.activity}
          subtitle={raid ? raidSummary(raid) : expedition.type_name}
          right={
            <Tag label={success ? 'Cleared' : 'Wiped'} color={success ? Colors.accent : Colors.danger} />
          }
        />

        {raid ? (
          // Up to six companions don't fit beside the text: the scene goes on top and the
          // story runs full width under it
          <>
            <RaidScene raid={raid} team={team} />
            {story.length > 0 && (
              <View style={styles.reportLines}>
                {story.map((line) => (
                  <ThemedText key={line} type="small" themeColor="text">
                    {line}
                  </ThemedText>
                ))}
              </View>
            )}
            <RaidReport raid={raid} />
          </>
        ) : (
          <View style={styles.reportBody}>
            <FireteamSprites team={team} />
            <View style={styles.reportLines}>
              {story.map((line) => (
                <ThemedText key={line} type="small" themeColor="text">
                  {line}
                </ThemedText>
              ))}
            </View>
          </View>
        )}

        {expedition.loot && <LootReveal loot={expedition.loot} />}

        {bondUps.length > 0 && <BondUps ups={bondUps} team={team} />}

        {friendshipUps.map((f) => (
          <FriendshipUp
            key={f.companion_ids.join('+')}
            names={pairNames(f, expedition.companion_ids, names)}
            friendship={f}
          />
        ))}

        <View style={styles.footer}>
          <View style={styles.footerReward}>
            <Reward bond={expedition.bond_xp ?? 0} each={team.length > 1} />
            {/* A wipe pays far less than the raid's +480 - say why */}
            {raid && !success && (
              <ThemedText type="small" themeColor="textMuted">
                More the further they get
              </ThemedText>
            )}
          </View>
          <PillButton label="Nice" onPress={onDismiss} variant="ghost" small />
        </View>
      </Card>
    </Animated.View>
  );
}

const TILE = 44;

const styles = StyleSheet.create({
  card: { gap: Spacing.three },
  backCard: { borderColor: `${Colors.accent}66` },
  reportCard: { borderColor: `${Colors.accent}66` },
  grow: { flex: 1 },

  bondUps: {
    gap: Spacing.two + 2,
    padding: Spacing.three - 4,
    borderRadius: Radius.lg,
    borderWidth: 1,
    borderColor: `${Colors.bond}66`,
    backgroundColor: `${Colors.bond}0F`,
  },
  bondUpsTitle: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two },
  bondUpRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two + 2 },
  bondUpPortrait: {
    width: 34,
    height: 34,
    borderRadius: Radius.sm,
    backgroundColor: Colors.backgroundSelected,
    alignItems: 'center',
    justifyContent: 'center',
  },
  bondUpLine: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two },
  bondUpHearts: { flexDirection: 'row', gap: 2 },

  header: { flexDirection: 'row', alignItems: 'center', gap: Spacing.three - 4 },
  tile: {
    width: TILE,
    height: TILE,
    borderRadius: Radius.md,
    alignItems: 'center',
    justifyContent: 'center',
  },
  titleBlock: { flex: 1, gap: 2 },
  pips: { flexDirection: 'row', gap: Spacing.one + 2, paddingRight: 2 },

  sceneCard: { padding: 0, gap: 0, overflow: 'hidden' },
  scenePips: { position: 'absolute', top: Spacing.three - 4, right: Spacing.three },
  sceneTrail: {
    position: 'absolute',
    left: Spacing.three,
    right: Spacing.three,
    bottom: Spacing.three - 2,
    flexDirection: 'row',
    alignItems: 'flex-end',
    gap: Spacing.two,
  },
  offerBody: { padding: Spacing.three, paddingTop: Spacing.two + 2, gap: Spacing.three - 4 },
  offerInfo: { flexDirection: 'row', alignItems: 'flex-start', gap: Spacing.three - 4 },
  offerTerms: { alignItems: 'flex-end', gap: 2 },
  seats: { flexDirection: 'row', gap: Spacing.one + 2 },
  seat: {
    width: 26,
    height: 26,
    borderRadius: 5,
    borderWidth: 1,
    borderStyle: 'dashed',
  },
  stat: { flexDirection: 'row', alignItems: 'center', gap: Spacing.one + 2 },

  footer: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    borderTopWidth: 1,
    borderTopColor: Colors.border,
    paddingTop: Spacing.two + 2,
  },
  specialty: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two },
  reward: { flexDirection: 'row', alignItems: 'center', gap: Spacing.one + 2 },

  // Fireteams: the journey scene runs edge to edge, the info sits under it. A blue edge
  // marks "yours, out in the world" (amber via backCard once they're home).
  fireteamCard: {
    padding: 0,
    gap: 0,
    overflow: 'hidden',
    borderWidth: 1.5,
    borderColor: `${Colors.arc}59`,
  },
  trailDot: { position: 'absolute', bottom: TRAIL_Y, width: 3, height: 3 },
  destination: { position: 'absolute', right: EDGE, bottom: TRAIL_Y - 6 },
  // Feet on the trail (sprites have a row or two of shadow under them)
  walkers: { position: 'absolute', bottom: TRAIL_Y - 10 },
  backTag: { position: 'absolute', top: Spacing.two + 2, left: Spacing.three },
  sceneEngram: { position: 'absolute', top: 2, right: Spacing.three - 4 },

  loot: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.three,
    padding: Spacing.three - 4,
    borderRadius: Radius.lg,
    borderWidth: 1,
  },
  lootArt: { width: 72, height: 72, alignItems: 'center', justifyContent: 'center' },
  lootText: { flex: 1 },
  lootLines: { gap: 2 },
  journeyInfo: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.three,
    padding: Spacing.three,
    paddingTop: Spacing.two + 4,
    borderTopWidth: 1,
    borderTopColor: Colors.border,
  },
  sprites: { flexDirection: 'row', alignItems: 'flex-end' },
  spriteOverlap: { marginLeft: -Spacing.four },

  footerReward: { gap: 2, flexShrink: 1 },
  reportBody: { flexDirection: 'row', alignItems: 'center', gap: Spacing.three },
  reportLines: { flex: 1, gap: Spacing.two },

  pressed: { opacity: 0.7, transform: [{ scale: 0.99 }] },
});
