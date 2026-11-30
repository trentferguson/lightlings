// Collections: every trinket companions can bring home from expeditions, set out on a
// shelf. Found ones sit in their colors; the rest are dark silhouettes, so you can see
// what's left to find. Tap one for its card. (The route is /trinkets; the page is
// titled Collections.)
import * as Haptics from '@/lib/haptics';
import { Stack } from 'expo-router';
import { useState } from 'react';
import { ActivityIndicator, StyleSheet, View } from 'react-native';
import Animated from 'react-native-reanimated';

import { ThemedText } from '@/components/themed-text';
import { CARD_RESIZE, TrinketCard } from '@/components/trinket-card';
import { TrinketShelf } from '@/components/trinket-shelf';
import { PixelDiamond } from '@/components/ui/pixel-diamond';
import { Screen } from '@/components/ui/screen';
import { ScreenTitle } from '@/components/ui/screen-title';
import { Tag } from '@/components/ui/tag';
import { Colors, Spacing } from '@/constants/theme';
import { useApiData } from '@/hooks/use-api-data';
import { api } from '@/lib/api';

export default function CollectionsScreen() {
  const data = useApiData(api.trinkets);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const collection = data.data;
  const items = collection?.trinkets ?? [];
  const selected =
    items.find((t) => t.id === selectedId) ?? items.find((t) => t.found) ?? items[0] ?? null;
  const select = (id: string) => {
    Haptics.selectionAsync();
    setSelectedId(id);
  };

  return (
    <Screen nativeHeader refreshing={data.refreshing} onRefresh={data.reload}>
      <Stack.Screen options={{ title: '' }} />
      <ScreenTitle
        title="Collections"
        right={
          collection && (
            <Tag label={`${collection.found}/${collection.total} found`} color={Colors.accent} />
          )
        }
      />

      {data.loading && <ActivityIndicator color={Colors.textSecondary} />}
      {data.error && (
        <ThemedText type="small" themeColor="danger">
          {data.error}
        </ThemedText>
      )}

      {selected && <TrinketCard trinket={selected} />}

      {items.length > 0 && (
        <Animated.View layout={CARD_RESIZE}>
          <TrinketShelf items={items} selectedId={selected?.id ?? null} onSelect={(t) => select(t.id)} />
        </Animated.View>
      )}

      {collection && (
        <Animated.View layout={CARD_RESIZE} style={styles.legend}>
          {collection.rarities.map((r) => (
            <View key={r.id} style={styles.legendItem}>
              <PixelDiamond size={7} color={r.color} />
              <ThemedText type="small" themeColor="textSecondary">
                {r.name}
              </ThemedText>
            </View>
          ))}
        </Animated.View>
      )}

      <Animated.View layout={CARD_RESIZE}>
        <ThemedText type="small" themeColor="textMuted" style={styles.hint}>
          Companions find trinkets on expeditions. Tougher destinations turn up rarer ones.
          Abilities work when the companion displaying the trinket goes along.
        </ThemedText>
      </Animated.View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  legend: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'center', gap: Spacing.three },
  legendItem: { flexDirection: 'row', alignItems: 'center', gap: Spacing.one + 2 },
  hint: { textAlign: 'center' },
});
