// Trinket abilities: rare-and-up trinkets help on expeditions while a companion on the
// fireteam has them on display. Shown in the rarity's color - a trinket thing, kept
// apart from friendship's arc blue.
import { StyleSheet, View } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { TrinketSprite } from '@/components/trinket-sprite';
import { PixelDiamond } from '@/components/ui/pixel-diamond';
import { Colors, Radius, Spacing } from '@/constants/theme';
import type { CarriedTrinket, CollectionTrinket, Trinket, TrinketAbility } from '@/lib/api';

// The newer effects' labels already say what they do ("No repeats")
const EFFECT_WORDS: Record<TrinketAbility['effect'], string> = {
  success: 'odds',
  loot_chance: 'finds',
  rarity_boost: 'rarity',
  faster: 'time',
  salvage: '',
  comms_relay: '',
  new_stock: '',
  honorary_specialist: '',
  friendship_bracelet: '',
  rarity_floor: 'finds',
  second_chance: '',
  echo: '',
};

// "[lantern] Ghostlight Lantern · Crow      +3% odds" - a trinket the fireteam you're
// picking would bring, and what it does (already in the odds and time). One whose
// conditions don't hold for this team is dimmed, with what it's waiting for.
export function TrinketOddsRow({
  carried,
  sprite,
  companionName,
}: {
  carried: CarriedTrinket;
  sprite: Trinket | null;
  companionName: string;
}) {
  const { ability, color, active } = carried;
  const word = EFFECT_WORDS[ability.effect];
  const value = active ? `${carried.value_label}${word ? ` ${word}` : ''}` : ability.condition;
  return (
    <View
      style={[styles.oddsRow, !active && styles.inactive]}
      accessible
      accessibilityLabel={
        active
          ? `${carried.name}, brought by ${companionName}: ${ability.description}, ${carried.value_label}`
          : `${carried.name}, brought by ${companionName}: not working on this trip. Only ${ability.condition}`
      }>
      <View style={styles.spriteBox}>{sprite && <TrinketSprite trinket={sprite} scale={2} />}</View>
      <ThemedText type="small" style={[styles.grow, { color }]} numberOfLines={1}>
        {carried.name} · {companionName}
      </ThemedText>
      <ThemedText type="pixel" style={{ color }} numberOfLines={1}>
        {value}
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
          ? `Expedition ability: ${name}, ${description}, ${ability.value_label}${ability.condition ? `, ${ability.condition}` : ''}`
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
        <View style={styles.valueCol}>
          <ThemedText type="pixel" style={{ color: trinket.color }}>
            {ability.value_label}
          </ThemedText>
          {ability.condition && (
            <ThemedText type="small" themeColor="textMuted" numberOfLines={1}>
              {ability.condition}
            </ThemedText>
          )}
        </View>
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
  inactive: { opacity: 0.45 },
  valueCol: { alignItems: 'flex-end', maxWidth: '40%' },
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
