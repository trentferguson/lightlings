// The raid's send sheet (the "fireteam roster" design, docs/other/expeditions-design.md):
// a glowing header, the encounters as tiles, the fireteam as six seats with the odds in
// the corner, and the rest of the bench as a strip below. Picking stays in
// app/expedition.tsx; these just draw it.
import { Pressable, ScrollView, StyleSheet, View } from 'react-native';
import Animated, { FadeIn } from 'react-native-reanimated';

import { Companion } from '@/components/companion';
import { percent } from '@/components/friendship';
import { ThemedText } from '@/components/themed-text';
import { PixelIcon } from '@/components/ui/pixel-icon';
import { Colors, Radius, Spacing } from '@/constants/theme';
import type { ChancePart, CompanionData, RaidOffer } from '@/lib/api';
import { isAway, isGeneralist, wholePercents } from '@/lib/expeditions';
import { timeUntil } from '@/lib/format';

const RAID_COLOR = Colors.void;

export function RaidHeader({
  offer,
  timeLeft,
  onClose,
}: {
  offer: RaidOffer;
  timeLeft: string;
  onClose: () => void;
}) {
  return (
    <View style={styles.header}>
      <View style={styles.glow} pointerEvents="none" />
      <PixelIcon name="raid" scale={5} color={RAID_COLOR} />
      <View style={styles.headerText}>
        <ThemedText type="label" style={{ color: RAID_COLOR }}>
          Weekly raid · {timeLeft} left
        </ThemedText>
        <ThemedText type="subtitle" style={styles.center}>
          {offer.activity}
        </ThemedText>
        {offer.location && (
          <ThemedText type="small" themeColor="textSecondary">
            {offer.location}
          </ThemedText>
        )}
      </View>
      <Pressable
        onPress={onClose}
        accessibilityRole="button"
        accessibilityLabel="Close"
        hitSlop={8}
        style={({ pressed }) => [styles.close, pressed && styles.pressed]}>
        <ThemedText type="heading" themeColor="textSecondary">
          ×
        </ThemedText>
      </Pressable>
    </View>
  );
}

// One tile per encounter, striped by how the last try went there: gold cleared, red
// where they wiped, plain where they never got (or there's no last try yet)
export function RaidEncounterTiles({ offer }: { offer: RaidOffer }) {
  const last = offer.last_time;
  const wipedAt = last && last.cleared < last.total ? last.cleared : null;
  const summary = !last
    ? 'First attempt'
    : wipedAt == null
      ? 'Cleared last time'
      : wipedAt === last.total - 1
        ? 'Wiped at the boss last time'
        : `Wiped at encounter ${wipedAt + 1} last time`;
  return (
    <View style={styles.section}>
      <View style={styles.sectionHead}>
        <ThemedText type="label" themeColor="textMuted">
          Encounters
        </ThemedText>
        <ThemedText
          type="small"
          themeColor={!last ? 'textMuted' : wipedAt == null ? 'accent' : 'danger'}>
          {summary}
        </ThemedText>
      </View>
      <View style={styles.tiles}>
        {offer.encounters.map((e, i) => {
          const stripe = !last
            ? Colors.backgroundSelected
            : i === wipedAt
              ? Colors.danger
              : i < last.cleared
                ? Colors.accent
                : Colors.backgroundSelected;
          const wiped = i === wipedAt;
          return (
            <View
              key={i}
              style={[styles.tile, { borderTopColor: stripe }, wiped && styles.tileWiped]}
              accessible
              accessibilityLabel={`${e.boss ? 'Final boss' : `Encounter ${i + 1}`}: ${e.name ?? 'unknown'}`}>
              <ThemedText type="pixel" style={{ color: wiped ? Colors.danger : e.boss ? RAID_COLOR : Colors.textMuted }}>
                {e.boss ? 'BOSS' : i + 1}
              </ThemedText>
              <ThemedText
                type="small"
                themeColor={e.name == null ? 'textMuted' : 'text'}
                numberOfLines={2}
                style={styles.tileName}>
                {e.name ?? '???'}
              </ThemedText>
            </View>
          );
        })}
      </View>
    </View>
  );
}

// The fireteam: the odds up top, then six seats - tap someone to send them back
export function RaidRoster({
  size,
  picked,
  specialists,
  chance,
  parts,
  avgBond,
  trinketColor,
  onRemove,
}: {
  size: number;
  picked: CompanionData[];
  specialists: string[];
  chance: number | null;
  parts: ChancePart[];
  avgBond: number | null;
  trinketColor: string;
  onRemove: (companion: CompanionData) => void;
}) {
  return (
    <View style={styles.roster}>
      <View style={styles.rosterHead}>
        <View style={styles.gap2}>
          <ThemedText type="label" style={{ color: RAID_COLOR }}>
            Fireteam · {picked.length} of {size}
          </ThemedText>
          {avgBond != null && (
            <ThemedText type="small" themeColor="textSecondary">
              avg Bond {Math.round(avgBond)}
            </ThemedText>
          )}
        </View>
        <View style={styles.odds}>
          <ThemedText type="pixelLarge" themeColor={chance != null ? 'text' : 'textMuted'}>
            {chance != null ? percent(chance) : '--'}
          </ThemedText>
          <ThemedText type="small" themeColor="textSecondary">
            to clear
          </ThemedText>
        </View>
      </View>

      {chance != null && parts.length > 0 && (
        <OddsBar parts={parts} chance={chance} trinketColor={trinketColor} />
      )}

      <View style={styles.seats}>
        {Array.from({ length: size }, (_, i) => {
          const member = picked[i];
          if (!member) {
            return (
              <View key={`empty-${i}`} style={styles.seat} accessible accessibilityLabel="Empty seat">
                <View style={styles.emptySeat}>
                  <ThemedText type="pixel" style={{ color: RAID_COLOR }}>
                    +
                  </ThemedText>
                </View>
                <ThemedText type="small" themeColor="textMuted">
                  Empty seat
                </ThemedText>
              </View>
            );
          }
          const specialty = specialists.includes(member.id)
            ? isGeneralist(member)
              ? 'All-rounder'
              : 'Specialty'
            : null;
          return (
            <Pressable
              key={member.id}
              onPress={() => onRemove(member)}
              accessibilityRole="button"
              accessibilityLabel={`Remove ${member.name}`}
              style={({ pressed }) => [styles.seat, pressed && styles.pressed]}>
              <View style={styles.shadow} />
              <Animated.View entering={FadeIn.duration(200)}>
                <Companion
                  companion={member}
                  variant={member.variants.find((v) => v.id === member.look)}
                  scale={1}
                />
              </Animated.View>
              <ThemedText type="smallBold" numberOfLines={1}>
                {member.name}
              </ThemedText>
              {specialty ? (
                <ThemedText type="small" themeColor="accent" numberOfLines={1}>
                  {specialty}
                </ThemedText>
              ) : (
                <ThemedText type="small" themeColor="bond">
                  Bond {member.bond.level}
                </ThemedText>
              )}
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

const PART_COLORS: Record<ChancePart['kind'], string> = {
  base: Colors.textMuted,
  fireteam: Colors.arc,
  specialty: Colors.accent,
  friends: Colors.bond,
  trinkets: Colors.accent,
  cap: Colors.textMuted,
};
const PART_NAMES: Record<ChancePart['kind'], string> = {
  base: 'base',
  fireteam: 'fireteam',
  specialty: 'specialists',
  friends: 'friends',
  trinkets: 'trinkets',
  cap: 'cap',
};

// The odds as a bar, one colored piece per source, with the numbers in a line under it.
// A cap trims the pieces to fit (the bar is the chance), and the legend says by how much.
function OddsBar({ parts, chance, trinketColor }: { parts: ChancePart[]; chance: number; trinketColor: string }) {
  const color = (kind: ChancePart['kind']) => (kind === 'trinkets' ? trinketColor : PART_COLORS[kind]);
  const gains = parts.filter((p) => p.amount > 0);
  const total = gains.reduce((sum, p) => sum + p.amount, 0);
  const scale = total > 0 ? Math.min(1, chance / total) : 0;
  const whole = wholePercents(
    parts.map((p) => p.amount),
    chance,
  );
  const shown = parts
    .map((part, i) => ({ part, value: whole[i] }))
    .filter(({ part, value }) => part.kind === 'base' || value !== 0);
  return (
    <View
      style={styles.gap6}
      accessible
      accessibilityLabel={`Odds: ${shown.map(({ part, value }) => `${value} percent ${PART_NAMES[part.kind]}`).join(', ')}`}>
      <View style={styles.bar}>
        {gains.map((p) => (
          <View key={p.kind} style={{ width: `${p.amount * scale * 100}%`, backgroundColor: color(p.kind) }} />
        ))}
      </View>
      <View style={styles.legend}>
        {shown.map(({ part, value }) => (
          <ThemedText key={part.kind} type="small" themeColor="textSecondary">
            <ThemedText type="smallBold" style={{ color: part.kind === 'base' ? Colors.text : color(part.kind) }}>
              {part.kind === 'base' ? '' : value > 0 ? '+' : '−'}
              {Math.abs(value)}
            </ThemedText>{' '}
            {PART_NAMES[part.kind]}
          </ThemedText>
        ))}
      </View>
    </View>
  );
}

// Whoever isn't picked, in a sideways strip. The one with you shows at the end, greyed.
export function RaidBench({
  candidates,
  specialists,
  withYou,
  onAdd,
}: {
  candidates: CompanionData[];
  specialists: string[];
  withYou: CompanionData | undefined;
  onAdd: (companion: CompanionData) => void;
}) {
  return (
    <View style={styles.section}>
      <ThemedText type="label" themeColor="textMuted">
        Bench · tap to add
      </ThemedText>
      {/* Bleeds to the screen edges so tiles scroll out from under the margin */}
      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        style={styles.bleed}
        contentContainerStyle={styles.strip}>
        {candidates.length === 0 && !withYou && (
          <ThemedText type="small" themeColor="textMuted">
            Everyone&apos;s in.
          </ThemedText>
        )}
        {candidates.map((companion) => {
          const away = isAway(companion);
          const specialty = specialists.includes(companion.id)
            ? isGeneralist(companion)
              ? 'All-rounder'
              : 'Specialty'
            : null;
          return (
            <Pressable
              key={companion.id}
              onPress={() => onAdd(companion)}
              disabled={away}
              accessibilityRole="button"
              accessibilityState={{ disabled: away }}
              accessibilityLabel={`Add ${companion.name}${specialty ? `, ${specialty}` : ''}${away ? ', away' : ''}`}
              style={({ pressed }) => [styles.benchTile, away && styles.dimmed, pressed && styles.pressed]}>
              <Companion
                companion={companion}
                variant={companion.variants.find((v) => v.id === companion.look)}
                scale={1}
              />
              <ThemedText type="smallBold" numberOfLines={1}>
                {companion.name}
              </ThemedText>
              <ThemedText
                type="small"
                themeColor={away ? 'textMuted' : specialty ? 'accent' : 'bond'}
                numberOfLines={1}>
                {away ? `Back in ${timeUntil(companion.away_until!)}` : (specialty ?? `Bond ${companion.bond.level}`)}
              </ThemedText>
            </Pressable>
          );
        })}
        {withYou && (
          <View
            style={[styles.benchTile, styles.withYou]}
            accessible
            accessibilityLabel={`${withYou.name}, with you, so staying home`}>
            <View style={styles.dimmed}>
              <Companion
                companion={withYou}
                variant={withYou.variants.find((v) => v.id === withYou.look)}
                scale={1}
              />
            </View>
            <ThemedText type="smallBold" themeColor="textSecondary" numberOfLines={1}>
              {withYou.name}
            </ThemedText>
            <ThemedText type="small" themeColor="textMuted">
              with you
            </ThemedText>
          </View>
        )}
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  pressed: { opacity: 0.7 },
  dimmed: { opacity: 0.45 },
  center: { textAlign: 'center' },
  gap2: { gap: 2 },
  gap6: { gap: 6 },
  bleed: { marginHorizontal: -Spacing.three },

  header: {
    alignItems: 'center',
    gap: Spacing.two,
    paddingTop: Spacing.two,
    paddingHorizontal: Spacing.five,
  },
  glow: {
    position: 'absolute',
    top: -Spacing.three,
    width: 180,
    height: 140,
    experimental_backgroundImage: `radial-gradient(circle at 50% 50%, ${RAID_COLOR}55 0%, ${RAID_COLOR}00 65%)`,
  },
  headerText: { alignItems: 'center', gap: 2 },
  close: {
    position: 'absolute',
    top: Spacing.three,
    right: 0,
    width: 40,
    height: 40,
    borderRadius: Radius.pill,
    borderWidth: 1,
    borderColor: Colors.border,
    backgroundColor: Colors.backgroundElement,
    alignItems: 'center',
    justifyContent: 'center',
  },

  section: { gap: Spacing.two },
  sectionHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline', gap: Spacing.two },
  tiles: { flexDirection: 'row', gap: 6 },
  tile: {
    flex: 1,
    minHeight: 72,
    justifyContent: 'space-between',
    gap: Spacing.one,
    padding: Spacing.two,
    paddingBottom: 6,
    borderRadius: Radius.md,
    borderTopWidth: 3,
    backgroundColor: Colors.backgroundElement,
  },
  tileWiped: { backgroundColor: `${Colors.danger}1F` },
  tileName: { fontSize: 12, lineHeight: 15 },

  roster: {
    gap: Spacing.three - 4,
    padding: Spacing.three - 2,
    borderRadius: Radius.lg,
    borderWidth: 1,
    borderColor: `${RAID_COLOR}59`,
    backgroundColor: Colors.backgroundElement,
    experimental_backgroundImage: `linear-gradient(180deg, ${RAID_COLOR}2E 0%, ${RAID_COLOR}05 100%)`,
  },
  rosterHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start' },
  odds: { flexDirection: 'row', alignItems: 'baseline', gap: 6 },
  bar: {
    flexDirection: 'row',
    height: 6,
    borderRadius: 3,
    overflow: 'hidden',
    backgroundColor: `${Colors.text}1A`,
  },
  legend: { flexDirection: 'row', flexWrap: 'wrap', columnGap: Spacing.three - 4, rowGap: 2 },
  seats: { flexDirection: 'row', flexWrap: 'wrap', rowGap: Spacing.one },
  seat: { width: '33.333%', alignItems: 'center', minHeight: 100 },
  shadow: {
    position: 'absolute',
    top: 54,
    width: 46,
    height: 10,
    borderRadius: 23,
    backgroundColor: 'rgba(0,0,0,0.3)',
  },
  emptySeat: {
    width: 52,
    height: 52,
    marginTop: 6,
    marginBottom: 6,
    borderRadius: 26,
    borderWidth: 1.5,
    borderStyle: 'dashed',
    borderColor: `${RAID_COLOR}8C`,
    alignItems: 'center',
    justifyContent: 'center',
  },

  strip: { gap: Spacing.two, paddingHorizontal: Spacing.three },
  benchTile: {
    width: 100,
    alignItems: 'center',
    paddingTop: Spacing.one,
    paddingBottom: Spacing.two,
    paddingHorizontal: Spacing.one,
    borderRadius: Radius.lg,
    borderWidth: 1,
    borderColor: Colors.border,
    backgroundColor: Colors.backgroundElement,
  },
  withYou: { borderStyle: 'dashed', backgroundColor: 'transparent' },
});
