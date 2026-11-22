// The raid's send sheet pieces (the "raid map" design, docs/other/expeditions-design.md):
// a header, the encounters as a map, the fireteam as a row of six seats, and the odds as
// a bar. The bench, picking and sending stay in app/expedition.tsx.
import { Fragment, type ReactNode, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import Animated, { FadeIn } from 'react-native-reanimated';
import Svg, { Path, Polyline } from 'react-native-svg';

import { Companion } from '@/components/companion';
import { percent } from '@/components/friendship';
import { OddsBar } from '@/components/odds-bar';
import { ThemedText } from '@/components/themed-text';
import { PixelHeart } from '@/components/ui/pixel-heart';
import { PixelIcon } from '@/components/ui/pixel-icon';
import { Colors, Radius, Spacing } from '@/constants/theme';
import type { ChancePart, CompanionData, RaidOffer } from '@/lib/api';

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
      <View style={styles.grow}>
        <ThemedText type="label" style={{ color: RAID_COLOR }}>
          Weekly Raid · {timeLeft} left
        </ThemedText>
        <ThemedText type="subtitle">{offer.activity}</ThemedText>
        {offer.location && (
          <ThemedText type="small" themeColor="textMuted">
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
        <Svg width={14} height={14} viewBox="0 0 14 14">
          <Path
            d="M2 2L12 12M12 2L2 12"
            stroke={Colors.textSecondary}
            strokeWidth={2}
            strokeLinecap="round"
          />
        </Svg>
      </Pressable>
    </View>
  );
}

const MAP_HEIGHT = 184;
const TILE = 44;
const BOSS_TILE = 60;
const HIGH = 72;
const LOW = 100;
const EDGE = 46;
const NAME_WIDTH = 84;

type Stop = { x: number; y: number; size: number };

// Evenly across the card, zigzagging so the path climbs to the boss
function stops(count: number, width: number): Stop[] {
  const step = count > 1 ? (width - 2 * EDGE) / (count - 1) : 0;
  return Array.from({ length: count }, (_, i) => {
    const boss = i === count - 1;
    return {
      x: EDGE + i * step,
      y: (count - 1 - i) % 2 === 0 ? HIGH : LOW,
      size: boss ? BOSS_TILE : TILE,
    };
  });
}

// The encounters as a map: a tile each along a dotted path, the boss's bigger. The last
// try marks them: a check where they cleared, red with the wipe count where they gave up.
export function RaidMap({ offer }: { offer: RaidOffer }) {
  const [width, setWidth] = useState(0);
  const last = offer.last_time;
  const points = stops(offer.encounters.length, width);

  return (
    <View style={styles.map} onLayout={(e) => setWidth(e.nativeEvent.layout.width)}>
      <View style={styles.mapHead}>
        <ThemedText type="label" themeColor="textSecondary">
          {offer.encounters.length} encounters
        </ThemedText>
        <View style={styles.reward}>
          <PixelHeart fill={1} scale={2} />
          <ThemedText type="pixel" themeColor="bond">
            +{offer.bond_xp}
          </ThemedText>
          <ThemedText type="small" themeColor="textSecondary">
            each
          </ThemedText>
        </View>
      </View>

      {width > 0 && (
        <>
          <Svg
            width={width}
            height={MAP_HEIGHT}
            style={StyleSheet.absoluteFill}
            pointerEvents="none">
            <Polyline
              points={points.map((p) => `${p.x},${p.y}`).join(' ')}
              fill="none"
              stroke={`${Colors.accent}8C`}
              strokeWidth={2}
              strokeDasharray="2 6"
              strokeLinecap="round"
            />
          </Svg>
          {offer.encounters.map((e, i) => {
            const { x, y, size } = points[i];
            const cleared = last != null && i < last.cleared;
            const wiped = last != null && i === last.cleared && last.cleared < last.total;
            const tint = cleared ? Colors.accent : wiped ? Colors.danger : null;
            const name = e.name ?? '???';
            return (
              <Fragment key={i}>
                <View
                  accessible
                  accessibilityLabel={`${e.boss ? 'Final boss' : `Encounter ${i + 1}`}: ${name}${
                    cleared ? ', cleared last time' : wiped ? ', wiped here last time' : ''
                  }`}
                  style={[
                    styles.tile,
                    {
                      left: x - size / 2,
                      top: y - size / 2,
                      width: size,
                      height: size,
                    },
                    e.boss && styles.bossTile,
                    tint != null && { borderColor: wiped ? tint : `${tint}80` },
                    wiped && { backgroundColor: `${Colors.danger}24` },
                  ]}>
                  {e.boss ? (
                    <PixelIcon name="raid" scale={3} color={wiped ? Colors.danger : RAID_COLOR} />
                  ) : (
                    <ThemedText
                      type="pixel"
                      style={[styles.tileNumber, { color: tint ?? Colors.textSecondary }]}>
                      {i + 1}
                    </ThemedText>
                  )}
                  {cleared && (
                    <View style={[styles.badge, styles.check]}>
                      <Svg width={9} height={9} viewBox="0 0 9 9">
                        <Path
                          d="M1 4.5L3.5 7L8 2"
                          stroke={Colors.onAccent}
                          strokeWidth={1.8}
                          fill="none"
                        />
                      </Svg>
                    </View>
                  )}
                  {wiped && last?.wiped_attempts != null && (
                    <View style={[styles.badge, styles.wipes]}>
                      <ThemedText type="pixel" style={styles.wipesText}>
                        x{last.wiped_attempts}
                      </ThemedText>
                    </View>
                  )}
                </View>
                <View
                  style={[styles.label, { left: x - NAME_WIDTH / 2, top: y + size / 2 + 6 }]}
                  importantForAccessibility="no-hide-descendants"
                  accessibilityElementsHidden>
                  <ThemedText
                    type={e.boss ? 'smallBold' : 'small'}
                    style={[styles.name, { color: e.boss ? Colors.text : Colors.textSecondary }]}>
                    {name}
                  </ThemedText>
                  {wiped && (
                    <ThemedText type="small" themeColor="danger" style={styles.note}>
                      wiped here last time
                    </ThemedText>
                  )}
                </View>
              </Fragment>
            );
          })}
        </>
      )}
    </View>
  );
}

// The fireteam as a row of six seats: whoever's picked (tap to remove), then empty ones
export function RaidSeats({
  size,
  picked,
  avgBond,
  onRemove,
}: {
  size: number;
  picked: CompanionData[];
  avgBond: number | null;
  onRemove: (companion: CompanionData) => void;
}) {
  return (
    <View style={styles.section}>
      <View style={styles.sectionHead}>
        <ThemedText type="label" themeColor="textMuted">
          Fireteam · {picked.length} of {size}
        </ThemedText>
        {avgBond != null && (
          <ThemedText type="small" themeColor="textSecondary">
            avg Bond {Math.round(avgBond)}
          </ThemedText>
        )}
      </View>
      <View style={styles.seats}>
        {Array.from({ length: size }, (_, i) => {
          const member = picked[i];
          return member ? (
            <Pressable
              key={member.id}
              onPress={() => onRemove(member)}
              accessibilityRole="button"
              accessibilityLabel={`Remove ${member.name}`}
              style={({ pressed }) => [styles.seat, pressed && styles.pressed]}>
              <Animated.View entering={FadeIn.duration(200)} style={styles.seatSprite}>
                <Companion
                  companion={member}
                  variant={member.variants.find((v) => v.id === member.look)}
                  scale={1}
                />
              </Animated.View>
            </Pressable>
          ) : (
            <View
              key={`empty-${i}`}
              style={[styles.seat, styles.emptySeat]}
              accessible
              accessibilityLabel="Empty seat">
              <ThemedText type="pixel" themeColor="textMuted">
                +
              </ThemedText>
            </View>
          );
        })}
      </View>
    </View>
  );
}

// The odds, big, with the bar under them (components/odds-bar.tsx). Friend and trinket
// rows go in as children.
export function RaidOdds({
  chance,
  baseSuccess,
  picking,
  parts,
  trinketColor,
  children,
}: {
  chance: number | null;
  baseSuccess: number;
  // Someone's picked, so a missing chance means they can't go
  picking: boolean;
  parts: ChancePart[];
  trinketColor: string;
  children?: ReactNode;
}) {
  return (
    <View style={styles.odds}>
      <View style={styles.oddsHead}>
        <ThemedText
          type="pixelLarge"
          themeColor={chance != null ? (chance >= 0.75 ? 'accent' : 'text') : 'textMuted'}>
          {chance != null ? percent(chance) : picking ? '--' : percent(baseSuccess)}
        </ThemedText>
        <ThemedText type="small" themeColor="textSecondary">
          {chance != null ? 'chance they clear it' : picking ? "can't go yet" : 'base odds'}
        </ThemedText>
      </View>
      <OddsBar parts={parts} chance={chance ?? baseSuccess} trinketColor={trinketColor} />
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  pressed: { opacity: 0.7 },
  grow: { flex: 1, gap: 2 },

  header: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: Spacing.three - 4,
  },
  close: {
    width: 40,
    height: 40,
    borderRadius: Radius.pill,
    borderWidth: 1,
    borderColor: Colors.border,
    backgroundColor: Colors.backgroundElement,
    alignItems: 'center',
    justifyContent: 'center',
  },

  map: {
    height: MAP_HEIGHT,
    borderRadius: Radius.lg,
    borderWidth: 1,
    borderColor: `${RAID_COLOR}59`,
    backgroundColor: Colors.backgroundElement,
    experimental_backgroundImage: `linear-gradient(180deg, ${RAID_COLOR}26 0%, ${RAID_COLOR}00 100%)`,
    overflow: 'hidden',
  },
  mapHead: {
    position: 'absolute',
    top: Spacing.two,
    left: Spacing.three - 2,
    right: Spacing.three - 2,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  reward: { flexDirection: 'row', alignItems: 'center', gap: 5 },
  tile: {
    position: 'absolute',
    borderRadius: Radius.md,
    borderWidth: 1,
    borderColor: `${Colors.text}1F`,
    backgroundColor: Colors.backgroundSelected,
    alignItems: 'center',
    justifyContent: 'center',
  },
  bossTile: { borderRadius: Radius.md + 2, borderWidth: 1.5 },
  tileNumber: { fontSize: 24, lineHeight: 26 },
  badge: {
    position: 'absolute',
    top: -7,
    right: -7,
    height: 18,
    borderRadius: 9,
    alignItems: 'center',
    justifyContent: 'center',
  },
  check: { width: 18, backgroundColor: Colors.accent },
  wipes: { paddingHorizontal: 5, backgroundColor: Colors.danger },
  wipesText: { fontSize: 16, lineHeight: 18, color: Colors.background },
  label: {
    position: 'absolute',
    width: NAME_WIDTH,
    alignItems: 'center',
    gap: 1,
  },
  name: { fontSize: 11, lineHeight: 14, textAlign: 'center' },
  note: { fontSize: 10, lineHeight: 13, textAlign: 'center' },

  section: { gap: Spacing.two },
  sectionHead: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'baseline',
    paddingHorizontal: Spacing.one,
  },
  seats: { flexDirection: 'row', gap: 6 },
  seat: {
    flex: 1,
    height: 62,
    borderRadius: Radius.md,
    backgroundColor: Colors.backgroundElement,
    alignItems: 'center',
    justifyContent: 'flex-end',
  },
  // The sprite is a touch wider than the seat; let it stand over the edges
  seatSprite: { width: 64, alignItems: 'center' },
  emptySeat: {
    justifyContent: 'center',
    backgroundColor: 'transparent',
    borderWidth: 1.5,
    borderStyle: 'dashed',
    borderColor: `${RAID_COLOR}80`,
  },

  odds: {
    gap: Spacing.two + 2,
    padding: Spacing.three - 2,
    borderRadius: Radius.lg,
    borderWidth: 1,
    borderColor: Colors.border,
    backgroundColor: Colors.backgroundElement,
  },
  oddsHead: { flexDirection: 'row', alignItems: 'baseline', gap: Spacing.two },
});
