// A trinket up close: big sprite in a little glow of its rarity, name, rarity, flavor,
// who first found it and where it drops. Unfound trinkets show as a silhouette and
// "???". Rare-and-up ones show their expedition ability in a panel under the flavor.
// Used on the Collections page and in Customize's trinket sheet.
import { StyleSheet, View } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { AbilityPanel } from '@/components/trinket-ability';
import { TrinketSprite } from '@/components/trinket-sprite';
import { Card } from '@/components/ui/card';
import { Tag } from '@/components/ui/tag';
import { Colors, Radius, Spacing } from '@/constants/theme';
import type { CollectionTrinket } from '@/lib/api';
import { shortDate } from '@/lib/format';

export function TrinketCard({ trinket }: { trinket: CollectionTrinket }) {
  const found = trinket.found;
  return (
    <Card style={styles.card}>
      <View style={styles.art}>
        {found && (
          <View
            style={[
              StyleSheet.absoluteFill,
              {
                experimental_backgroundImage: `radial-gradient(circle at 50% 55%, ${trinket.color}40 0%, ${trinket.color}00 68%)`,
              },
            ]}
          />
        )}
        <TrinketSprite trinket={trinket} scale={5} silhouette={!found} />
      </View>
      <View style={styles.text}>
        <ThemedText type="heading" style={found ? { color: trinket.color } : undefined}>
          {found ? trinket.name : '???'}
        </ThemedText>
        <Tag label={trinket.rarity_name} color={trinket.color} />
        {found && (
          <ThemedText type="small" themeColor="text">
            &ldquo;{trinket.flavor}&rdquo;
          </ThemedText>
        )}
        <AbilityPanel trinket={trinket} />
        {trinket.first_found && (
          <ThemedText type="small" themeColor="textSecondary">
            Found by {trinket.first_found.finder} in {trinket.first_found.activity} ·{' '}
            {shortDate(trinket.first_found.at)}
          </ThemedText>
        )}
        <ThemedText type="small" themeColor="textMuted">
          Drops from: {trinket.sources.join(', ')}
        </ThemedText>
      </View>
    </Card>
  );
}

const styles = StyleSheet.create({
  card: { flexDirection: 'row', alignItems: 'center', gap: Spacing.three },
  art: {
    width: 104,
    height: 104,
    borderRadius: Radius.md,
    overflow: 'hidden',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: Colors.background,
  },
  text: { flex: 1, gap: Spacing.one + 2 },
});
