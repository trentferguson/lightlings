// The weekly raid's pieces: its card above Today's board and the report's scene and
// encounter rows. The send sheet's are in raid-send.tsx.
// Design: docs/other/expeditions-design.md (Raids).
import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { Companion } from '@/components/companion';
import { SceneSky } from '@/components/expedition-scene';
import { percent } from '@/components/friendship';
import { ThemedText } from '@/components/themed-text';
import { PixelDiamond } from '@/components/ui/pixel-diamond';
import { PixelIcon } from '@/components/ui/pixel-icon';
import { Colors, Radius, Spacing } from '@/constants/theme';
import type { CompanionData, RaidProgress, RaidView } from '@/lib/api';
import { timeUntil } from '@/lib/format';

const RAID_COLOR = Colors.void;

const SEAT = 64;

// The weekly raid's card above Today's board: the name, one bar per encounter and the
// countdown. Open, the bars are how the last try went and it shows the best odds; once
// back they're this week's.
export function RaidStrip({
  raid,
  now,
  onPress,
}: {
  raid: RaidView;
  now: Date;
  onPress: () => void;
}) {
  const left = timeUntil(raid.week_end, now);
  if (raid.status === 'locked' || !raid.offer) {
    return (
      <View
        style={[styles.strip, styles.quiet]}
        accessible
        accessibilityLabel={`Raids unlock at level ${raid.unlock_level}`}>
        <RaidTile color={Colors.textMuted} quiet />
        <View style={styles.grow}>
          <ThemedText type="heading" themeColor="textSecondary">
            Weekly raid
          </ThemedText>
          <ThemedText type="small" themeColor="textMuted">
            Unlocks at level {raid.unlock_level}
          </ThemedText>
        </View>
      </View>
    );
  }

  const offer = raid.offer;
  const name = (
    <ThemedText type="heading" numberOfLines={1} style={styles.name}>
      {offer.activity}
    </ThemedText>
  );

  if (raid.status === 'open') {
    const odds = offer.best_chance != null ? `, ${percent(offer.best_chance)} odds` : '';
    return (
      <Pressable
        onPress={onPress}
        accessibilityRole="button"
        accessibilityLabel={`Weekly raid: ${offer.activity}, ${left} left${odds}`}
        style={({ pressed }) => pressed && styles.pressed}>
        <View style={styles.strip}>
          <RaidTile color={Colors.accent} />
          <View style={styles.grow}>
            {name}
            <View style={styles.inline}>
              <EncounterPips raid={raid} />
              <ThemedText type="small" themeColor="textMuted" numberOfLines={1}>
                {left} left
              </ThemedText>
            </View>
          </View>
          {offer.best_chance != null && (
            <View style={styles.odds}>
              <ThemedText type="pixel" style={{ color: RAID_COLOR }}>
                {percent(offer.best_chance)}
              </ThemedText>
              <ThemedText type="small" themeColor="textMuted">
                odds
              </ThemedText>
            </View>
          )}
          <ThemedText type="heading" themeColor="textMuted">
            ›
          </ThemedText>
        </View>
      </Pressable>
    );
  }

  const status = !raid.result ? 'Fireteam inside' : `next in ${left}`;
  const how = raid.result === 'cleared' ? 'cleared, ' : raid.result === 'wiped' ? 'wiped, ' : '';
  return (
    <View
      style={[styles.strip, styles.quiet]}
      accessible
      accessibilityLabel={`Weekly raid: ${offer.activity}, ${how}${raid.result ? `next raid in ${left}` : 'fireteam inside'}`}>
      <RaidTile color={Colors.textMuted} />
      <View style={styles.grow}>
        {name}
        <View style={styles.inline}>
          <EncounterPips raid={raid} />
          <ThemedText
            type="small"
            numberOfLines={1}
            style={{ color: raid.result ? Colors.textMuted : Colors.arc }}>
            {status}
          </ThemedText>
        </View>
      </View>
    </View>
  );
}

function RaidTile({ color, quiet }: { color: string; quiet?: boolean }) {
  return (
    <View style={[styles.tile, quiet && styles.tileQuiet]}>
      <PixelIcon name="raid" scale={3} color={color} />
    </View>
  );
}

// One bar per encounter (the boss's wider): gold for cleared, red where they wiped.
// Open, that's the last try at this raid; once back, this week's.
function EncounterPips({ raid }: { raid: RaidView }) {
  const offer = raid.offer!;
  const cleared =
    raid.status === 'open'
      ? (offer.last_time?.cleared ?? null)
      : raid.result
        ? (raid.cleared ?? (raid.result === 'cleared' ? offer.encounters.length : 0))
        : null;
  return (
    <View style={styles.pips}>
      {offer.encounters.map((e, i) => (
        <View
          key={i}
          style={[
            styles.pip,
            e.boss && styles.bossPip,
            cleared != null && i < cleared && { backgroundColor: Colors.accent },
            cleared != null && i === cleared && { backgroundColor: Colors.danger },
          ]}
        />
      ))}
    </View>
  );
}

const SCENE_HEIGHT = 96;

// The report's scene: the fireteam in one row, spaced as wide as the card allows
// (overlapping only when six don't fit). The sky says how it went - red on a wipe, gold
// on a clear, where they hop. The rows below tell how far they got.
export function RaidScene({ raid, team }: { raid: RaidProgress; team: CompanionData[] }) {
  const [width, setWidth] = useState(0);
  const wiped = raid.cleared < raid.total;
  const step =
    team.length > 1 ? Math.min(SEAT + 4, (width - 2 * Spacing.two - SEAT) / (team.length - 1)) : 0;
  const rowWidth = SEAT + step * (team.length - 1);

  return (
    <SceneSky
      color={wiped ? Colors.danger : Colors.accent}
      height={SCENE_HEIGHT}
      style={styles.scene}
      onLayout={(e) => setWidth(e.nativeEvent.layout.width)}
      accessible
      accessibilityLabel={
        wiped
          ? `They got through ${raid.cleared} of ${raid.total} encounters before wiping`
          : `They cleared all ${raid.total} encounters`
      }>
      {width > 0 && (
        <View style={[styles.sceneRow, { left: (width - rowWidth) / 2, width: rowWidth }]}>
          {team.map((companion, i) => (
            <View key={companion.id} style={[styles.sceneSeat, { left: i * step }]}>
              <Companion
                companion={companion}
                variant={companion.variants.find((v) => v.id === companion.look)}
                scale={1}
                celebrate={wiped ? 0 : 1}
              />
            </View>
          ))}
        </View>
      )}
    </SceneSky>
  );
}

// "Wiped at encounter 2 of 4", for the report's header
export function raidSummary(raid: RaidProgress): string {
  if (raid.cleared >= raid.total) return `All ${raid.total} encounters cleared`;
  if (raid.cleared === raid.total - 1) return 'Wiped at the final boss';
  return `Wiped at encounter ${raid.cleared + 1} of ${raid.total}`;
}

// The report's rows: cleared encounters are just a name; the one that decided it (the
// wipe, or the last on a clear) gets its line. The ones they never reached share a line.
export function RaidReport({ raid }: { raid: RaidProgress }) {
  const unreached = raid.total - raid.encounters.length;
  const others = unreached - 1;
  return (
    <View style={styles.report}>
      {raid.encounters.map((e, i) => (
        <View key={i} style={styles.row}>
          <View style={styles.rowMarker}>
            <PixelDiamond size={9} color={markerColor(e.result)} />
          </View>
          <View style={styles.grow}>
            <View style={styles.inline}>
              <ThemedText type="smallBold">{e.name}</ThemedText>
              {e.result === 'wiped' && (
                <ThemedText type="pixel" themeColor="danger">
                  WIPED x{e.attempts}
                </ThemedText>
              )}
            </View>
            {e.line && (
              <ThemedText type="small" themeColor="textSecondary">
                {e.line}
              </ThemedText>
            )}
          </View>
        </View>
      ))}
      {unreached > 0 && (
        <View style={styles.row}>
          <View style={styles.rowMarker}>
            <View style={styles.unreached} />
          </View>
          <ThemedText type="small" themeColor="textMuted" style={styles.grow}>
            Never reached:{' '}
            {others > 0
              ? `${others} encounter${others === 1 ? '' : 's'} and the final boss`
              : 'the final boss'}
          </ThemedText>
        </View>
      )}
    </View>
  );
}

function markerColor(result: 'cleared' | 'wiped'): string {
  return result === 'wiped' ? Colors.danger : Colors.accent;
}

const styles = StyleSheet.create({
  pressed: { opacity: 0.7 },
  grow: { flex: 1, gap: 2, minWidth: 0 },
  inline: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two },

  strip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.three - 4,
    padding: Spacing.two + 2,
    paddingRight: Spacing.three - 4,
    borderRadius: Radius.lg,
    borderWidth: 1,
    borderColor: `${RAID_COLOR}73`,
    backgroundColor: Colors.backgroundElement,
    experimental_backgroundImage: `linear-gradient(90deg, ${RAID_COLOR}29 0%, ${RAID_COLOR}00 70%)`,
  },
  quiet: { borderColor: Colors.border, experimental_backgroundImage: 'none' },
  tile: {
    width: 44,
    height: 44,
    borderRadius: Radius.md,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: `${Colors.accent}24`,
  },
  tileQuiet: { backgroundColor: Colors.backgroundSelected },
  name: { fontSize: 20, lineHeight: 24 },
  odds: { alignItems: 'flex-end' },
  pips: { flexDirection: 'row', gap: 3 },
  pip: {
    width: 16,
    height: 6,
    borderRadius: 3,
    backgroundColor: `${Colors.text}24`,
  },
  bossPip: { width: 26 },

  scene: { borderRadius: Radius.md },
  sceneRow: { position: 'absolute', bottom: Spacing.two, height: SEAT },
  sceneSeat: { position: 'absolute', bottom: 0 },

  report: { gap: Spacing.two },
  row: {
    flexDirection: 'row',
    gap: Spacing.three - 4,
    alignItems: 'flex-start',
  },
  rowMarker: {
    width: 16,
    height: 20,
    alignItems: 'center',
    justifyContent: 'center',
  },
  unreached: {
    width: 10,
    height: 10,
    borderWidth: 1.5,
    borderStyle: 'dashed',
    borderColor: `${Colors.text}40`,
    transform: [{ rotate: '45deg' }],
  },
});
