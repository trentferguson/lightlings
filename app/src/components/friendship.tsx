// Fireteam friendship: companions who go on expeditions together become friends. It's
// arc blue with a pixel link - an expedition thing, kept apart from Bond's pink.
import { type StyleProp, StyleSheet, View, type ViewStyle } from 'react-native';

import { CompanionPortrait } from '@/components/companion-portrait';
import { ThemedText } from '@/components/themed-text';
import { PixelDiamond } from '@/components/ui/pixel-diamond';
import { PixelIcon } from '@/components/ui/pixel-icon';
import { Colors, Radius, Spacing } from '@/constants/theme';
import type { CompanionData, Friendship } from '@/lib/api';

export const percent = (x: number) => `${Math.round(x * 100)}%`;

export function pairNames(friendship: Friendship, order: string[], names: Map<string, string>) {
  const ids = [...friendship.companion_ids].sort((a, b) => indexOr(order, a) - indexOr(order, b));
  return ids.map((id) => names.get(id) ?? id);
}

function indexOr(list: string[], id: string) {
  const i = list.indexOf(id);
  return i === -1 ? list.length : i;
}

export function FriendTierPips({ friendship }: { friendship: Friendship }) {
  return (
    <View
      style={styles.pips}
      accessible
      accessibilityLabel={
        friendship.tier
          ? `${friendship.tier}, tier ${friendship.tier_rank} of ${friendship.tier_count}`
          : 'Not friends yet'
      }>
      {Array.from({ length: friendship.tier_count }, (_, i) => (
        <PixelDiamond
          key={i}
          size={7}
          color={i < friendship.tier_rank ? Colors.arc : Colors.backgroundSelected}
        />
      ))}
    </View>
  );
}

// "∞ Crow & Engram · Squadmates      +2%" - a friendly pair on the fireteam
// you're picking, and what they add to the odds
export function FriendshipOddsRow({
  names,
  friendship,
}: {
  names: string[];
  friendship: Friendship;
}) {
  return (
    <View style={styles.oddsRow}>
      <PixelIcon name="link" color={Colors.arc} scale={2} />
      <ThemedText type="small" themeColor="textSecondary" style={styles.grow} numberOfLines={1}>
        {names.join(' & ')} · {friendship.tier}
      </ThemedText>
      <ThemedText type="pixel" themeColor="bond">
        +{percent(friendship.bonus)}
      </ThemedText>
    </View>
  );
}

export function FriendshipUp({ names, friendship }: { names: string[]; friendship: Friendship }) {
  return (
    <View style={styles.up}>
      <View style={styles.stripIcon}>
        <PixelIcon name="link" color={Colors.arc} scale={3} />
      </View>
      <View style={styles.grow}>
        <ThemedText type="smallBold">
          {names.join(' and ')} are now {friendship.tier}
        </ThemedText>
        <ThemedText type="small" themeColor="textSecondary">
          +{percent(friendship.bonus)} when they go together
          {friendship.next_tier && ` · ${friendship.next_tier} at ${friendship.next_at} trips`}
        </ThemedText>
      </View>
      <FriendTierPips friendship={friendship} />
    </View>
  );
}

// "Squadmates · 5 more to Friends" / "2 trips together · 1 more to Squadmates"
export function friendshipProgress(friendship: Friendship): string {
  const { trips, tier, next_tier, next_at } = friendship;
  const now = tier ?? `${trips} trip${trips === 1 ? '' : 's'} together`;
  if (!next_tier || next_at == null) return `${now} · top tier`;
  return `${now} · ${next_at - trips} more to ${next_tier}`;
}

// Its closest friend - the first friend with a tier, else whoever it's been out
// with most. Null until it's been on an expedition with someone.
export function bestFriendOf(
  companion: CompanionData,
  companions: CompanionData[],
): { best: Friendship; friend: CompanionData } | null {
  const best = companion.friends.find((f) => f.tier) ?? companion.friends[0];
  const friend = best && companions.find((c) => c.id === best.companion_id);
  return best && friend ? { best, friend } : null;
}

export function BestFriend({
  companion,
  companions,
  style,
}: {
  companion: CompanionData;
  companions: CompanionData[];
  style?: StyleProp<ViewStyle>;
}) {
  const found = bestFriendOf(companion, companions);
  if (!found) return null;
  const { best, friend } = found;
  return (
    <View style={[styles.best, style]}>
      <View style={styles.portrait}>
        <CompanionPortrait
          companion={friend}
          variant={friend.variants.find((v) => v.id === friend.look)}
          size={28}
          // ~30pt on a 3x screen, about the size of the trait icons above it
          devicePixels={2}
        />
      </View>
      <View style={styles.bestText}>
        <ThemedText type="small">
          <ThemedText type="smallBold">Best friend</ThemedText> · {friend.name}
        </ThemedText>
        <ThemedText type="small" themeColor="textMuted">
          {friendshipProgress(best)}
        </ThemedText>
      </View>
      <FriendTierPips friendship={best} />
    </View>
  );
}

const styles = StyleSheet.create({
  grow: { flex: 1 },
  // Matches the Bond-up strip's portrait slot (STRIP_ICON in expedition-cards)
  stripIcon: { width: 36, alignItems: 'center' },
  pips: { flexDirection: 'row', gap: Spacing.one + 2, paddingRight: 2 },
  oddsRow: {
    alignSelf: 'stretch',
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.two,
  },
  up: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.three - 4,
    padding: Spacing.three - 4,
    borderRadius: Radius.lg,
    borderWidth: 1,
    borderColor: `${Colors.arc}66`,
    backgroundColor: `${Colors.arc}0F`,
  },
  best: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.three - 4,
  },
  // As wide as the trait tiles above it on Customize, so the text lines up
  portrait: { width: 40, height: 32, alignItems: 'center', justifyContent: 'center' },
  bestText: { flex: 1 },
});
