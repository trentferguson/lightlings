// Trinket abilities: rare-and-up trinkets help on expeditions while a companion on the
// fireteam has them on display. Shown in the rarity's color - a trinket thing, kept
// apart from friendship's arc blue.
import { StyleSheet, View } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { TrinketSprite } from '@/components/trinket-sprite';
import { Colors, Radius, Spacing } from '@/constants/theme';
import type { CarriedTrinket, CollectionTrinket, Trinket, TrinketAbility } from '@/lib/api';

const EFFECT_WORDS: Record<TrinketAbility['effect'], string> = {
  success: 'odds',
  loot_chance: 'finds',
  rarity_boost: 'rarity',
  faster: 'time',
};

// "[lantern] Ghostlight Lantern · Crow      +3% odds" - a trinket the fireteam you're
// picking would bring, and what it does (already in the odds and time)
export function TrinketOddsRow({
  carried,
  sprite,
  companionName,
}: {
  carried: CarriedTrinket;
  sprite: Trinket | null;
  companionName: string;
}) {
  const { ability, color } = carried;
  return (
    <View
      style={styles.oddsRow}
      accessible
      accessibilityLabel={`${carried.name}, brought by ${companionName}: ${ability.description}, ${ability.value_label}`}>
      <View style={styles.spriteBox}>{sprite && <TrinketSprite trinket={sprite} scale={2} />}</View>
      <ThemedText type="small" style={[styles.grow, { color }]} numberOfLines={1}>
        {carried.name} · {companionName}
      </ThemedText>
      <ThemedText type="pixel" style={{ color }}>
        {ability.value_label} {EFFECT_WORDS[ability.effect]}
      </ThemedText>
    </View>
  );
}

// On the trinket card: what its ability does, and when. An unfound trinket only lets on
// that it has one.
export function AbilityPanel({ trinket }: { trinket: CollectionTrinket }) {
  const ability = trinket.ability;
  if (!ability) return null;
  if (!trinket.found) {
    return (
      <View style={[styles.panel, styles.panelLocked]}>
        <ThemedText type="label" themeColor="textMuted">
          Expedition ability
        </ThemedText>
        <ThemedText type="small" themeColor="textMuted">
          Find it to learn what it does.
        </ThemedText>
      </View>
    );
  }
  const color = trinket.color;
  return (
    <View style={[styles.panel, { borderColor: `${color}55`, backgroundColor: `${color}10` }]}>
      <ThemedText type="label" style={{ color }}>
        Expedition ability
      </ThemedText>
      <View style={styles.titleRow}>
        <ThemedText type="smallBold" style={styles.grow}>
          {ability.name}
        </ThemedText>
        <ThemedText type="pixel" style={{ color }}>
          {ability.value_label}
        </ThemedText>
      </View>
      <ThemedText type="small" themeColor="textSecondary">
        {ability.description}
      </ThemedText>
      <ThemedText type="small" themeColor="textMuted">
        Works when the companion displaying it goes along.
      </ThemedText>
    </View>
  );
}

const styles = StyleSheet.create({
  grow: { flex: 1 },
  oddsRow: {
    alignSelf: 'stretch',
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.two,
  },
  spriteBox: { width: 26, alignItems: 'center', justifyContent: 'center' },
  panel: {
    gap: Spacing.one,
    paddingVertical: Spacing.two + 2,
    paddingHorizontal: Spacing.three - 4,
    borderRadius: Radius.md,
    borderWidth: 1,
  },
  panelLocked: { borderColor: Colors.backgroundSelected },
  titleRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two },
});
