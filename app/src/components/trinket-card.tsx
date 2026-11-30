// A trinket up close, like an item inspect: a band in its rarity's color with the name,
// then the flavor (or, until it's found, where it drops) and its expedition ability
// (rare and up). No art - the shelf beside it already shows the sprite.
// Used on the Collections page and in Customize's trinket sheet.
import { StyleSheet, View } from 'react-native';
import Animated, { FadeIn, FadeOut, LinearTransition } from 'react-native-reanimated';

import { ThemedText } from '@/components/themed-text';
import { AbilityPanel } from '@/components/trinket-ability';
import { Colors, Fonts, Radius, Spacing } from '@/constants/theme';
import type { CollectionTrinket } from '@/lib/api';

// Trinkets without an ability have a shorter card. Its height eases between them; pass
// this to whatever sits below the card too, so it slides along instead of jumping.
export const CARD_RESIZE = LinearTransition.duration(200);

export function TrinketCard({ trinket }: { trinket: CollectionTrinket }) {
  const found = trinket.found;
  return (
    <Animated.View layout={CARD_RESIZE} style={styles.card}>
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
          style={found && styles.flavor}>
          {/* Until it's found, where to look takes the flavor's place */}
          {found ? (
            <>&ldquo;{trinket.flavor}&rdquo;</>
          ) : trinket.gift_level ? (
            `A gift at level ${trinket.gift_level}`
          ) : (
            `Drops from: ${trinket.sources.join(', ')}`
          )}
        </ThemedText>
        {trinket.ability && (
          <Animated.View entering={FadeIn.duration(200)} exiting={FadeOut.duration(120)}>
            <AbilityPanel trinket={trinket} />
          </Animated.View>
        )}
      </View>
    </Animated.View>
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
});
