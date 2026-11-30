// A trinket up close, like an item inspect: a band in its rarity's color with the name,
// then the flavor, its expedition ability and who first found it (or where it drops, if
// not found yet). No art - the shelf beside it already shows the sprite. Every part but
// the flavor (one or two lines) has a fixed height, so the card barely moves as you tap
// along the shelf. Used on the Collections page and in Customize's trinket sheet.
import { StyleSheet, View } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { AbilityPanel } from '@/components/trinket-ability';
import { Colors, Fonts, Radius, Spacing } from '@/constants/theme';
import type { CollectionTrinket } from '@/lib/api';
import { shortDate } from '@/lib/format';

export function TrinketCard({ trinket }: { trinket: CollectionTrinket }) {
  const found = trinket.found;
  return (
    <View style={styles.card}>
      <View
        style={[
          styles.band,
          { backgroundColor: `${trinket.color}1F`, borderBottomColor: `${trinket.color}40` },
        ]}>
        <ThemedText type="heading" numberOfLines={1} themeColor={found ? 'text' : 'textMuted'}>
          {found ? trinket.name : '???'}
        </ThemedText>
        <ThemedText type="label" style={{ color: trinket.color }}>
          {trinket.rarity_name} trinket
        </ThemedText>
      </View>
      <View style={styles.body}>
        <ThemedText
          type="small"
          themeColor={found ? 'text' : 'textMuted'}
          numberOfLines={2}
          style={styles.flavor}>
          {found ? <>&ldquo;{trinket.flavor}&rdquo;</> : 'Not found yet.'}
        </ThemedText>
        <AbilityPanel trinket={trinket} />
        <View style={styles.divider} />
        <ThemedText type="small" themeColor="textMuted" numberOfLines={1}>
          {trinket.gift_level
            ? found
              ? `A gift for reaching level ${trinket.gift_level}`
              : `A gift at level ${trinket.gift_level}`
            : trinket.first_found
              ? `Found by ${trinket.first_found.finder} in ${trinket.first_found.activity} · ${shortDate(trinket.first_found.at)}`
              : `Drops from: ${trinket.sources.join(', ')}`}
        </ThemedText>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: Colors.backgroundElement,
    borderColor: Colors.border,
    borderWidth: 1,
    borderRadius: Radius.lg,
    overflow: 'hidden',
  },
  band: {
    gap: 3,
    paddingHorizontal: Spacing.three,
    paddingTop: Spacing.three - 2,
    paddingBottom: Spacing.three - 4,
    borderBottomWidth: 1,
  },
  body: { gap: Spacing.three - 2, padding: Spacing.three, paddingTop: Spacing.three - 2 },
  flavor: { fontFamily: Fonts.bodyItalic },
  divider: { height: StyleSheet.hairlineWidth, backgroundColor: Colors.border },
});
