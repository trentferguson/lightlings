// Trinket abilities: rare-and-up trinkets help on expeditions while a companion on the
// fireteam has them on display. Shown in the rarity's color - a trinket thing, kept
// apart from friendship's arc blue.
import { StyleSheet, View } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { TrinketSprite } from '@/components/trinket-sprite';
import { PixelDiamond } from '@/components/ui/pixel-diamond';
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

// On the trinket card: what its ability does, as one row - a tile in the rarity's color,
// the name and description, the value on the right. Always the same row, also for
// trinkets without one (and unfound ones only let on that they have one), so the card
// keeps its height as you tap along the shelf.
export function AbilityPanel({ trinket }: { trinket: CollectionTrinket }) {
  const ability = trinket.ability;
  const known = ability && trinket.found;
  const [name, description] = !ability
    ? ['No ability', 'Rare and up trinkets have one']
    : !trinket.found
      ? ['Hidden ability', 'Find it to learn what it does']
      : [ability.name, ability.description];
  return (
    <View
      style={styles.panel}
      accessible
      accessibilityLabel={
        known
          ? `Expedition ability: ${name}, ${description}, ${ability.value_label}`
          : `${name}. ${description}`
      }>
      <View
        style={[
          styles.abilityTile,
          { backgroundColor: known ? `${trinket.color}1F` : `${Colors.text}0D` },
        ]}>
        <PixelDiamond size={9} color={known ? trinket.color : Colors.backgroundSelected} />
      </View>
      <View style={styles.grow}>
        <ThemedText type="smallBold" themeColor={known ? 'text' : 'textMuted'} numberOfLines={1}>
          {name}
        </ThemedText>
        <ThemedText type="small" themeColor="textSecondary" numberOfLines={1}>
          {description}
        </ThemedText>
      </View>
      {known && (
        <ThemedText type="pixel" style={{ color: trinket.color }}>
          {ability.value_label}
        </ThemedText>
      )}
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
  panel: { flexDirection: 'row', alignItems: 'center', gap: Spacing.three - 4 },
  abilityTile: {
    width: 36,
    height: 36,
    borderRadius: Radius.sm + 2,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
