// Trinkets on wooden shelves in a little cabinet - the Collections page, and the
// sheet you pick display trinkets from on Customize. Each shelf holds three, with
// a rarity pip on the plank's front under each one.
import { Pressable, StyleSheet, View } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { TrinketSprite } from '@/components/trinket-sprite';
import { PixelDiamond } from '@/components/ui/pixel-diamond';
import { Colors, Radius, Spacing } from '@/constants/theme';
import type { CollectionTrinket } from '@/lib/api';

const PER_SHELF = 3;
const CELL_HEIGHT = 76;
const PLANK_TOP = '#6B5348';
const PLANK_FACE = '#43342F';
const PLANK_PIP_EMPTY = '#5A463E';
const FRAME = 'linear-gradient(180deg, #6B5348 0%, #43342F 100%)';
const GLOWING = new Set(['legendary', 'exotic']);

type Props = {
  items: CollectionTrinket[];
  selectedId?: string | null;
  onSelect: (trinket: CollectionTrinket) => void;
  equippedIds?: string[];
};

export function TrinketShelf({ items, selectedId, onSelect, equippedIds }: Props) {
  const shelves: (CollectionTrinket | null)[][] = [];
  for (let i = 0; i < items.length; i += PER_SHELF) {
    const row: (CollectionTrinket | null)[] = items.slice(i, i + PER_SHELF);
    // Pad the last shelf so every shelf spaces its items the same way
    while (row.length < PER_SHELF) row.push(null);
    shelves.push(row);
  }

  return (
    <View style={styles.frame}>
      <View style={styles.case}>
        {shelves.map((row, i) => (
          <View key={i}>
            <View style={styles.row}>
              {row.map((trinket, j) =>
                trinket ? (
                  <ShelfItem
                    key={trinket.id}
                    trinket={trinket}
                    selected={trinket.id === selectedId}
                    equipped={equippedIds?.includes(trinket.id) ?? false}
                    onPress={() => onSelect(trinket)}
                  />
                ) : (
                  <View key={`empty-${j}`} style={styles.cell} />
                ),
              )}
            </View>
            <View style={styles.plankTop} />
            <View style={styles.plankFace}>
              {row.map((trinket, j) => (
                <View key={j} style={styles.pipCell}>
                  {trinket && (
                    <PixelDiamond size={5} color={trinket.found ? trinket.color : PLANK_PIP_EMPTY} />
                  )}
                </View>
              ))}
            </View>
            <View style={styles.plankShadow} />
          </View>
        ))}
      </View>
    </View>
  );
}

function ShelfItem({
  trinket,
  selected,
  equipped,
  onPress,
}: {
  trinket: CollectionTrinket;
  selected: boolean;
  equipped: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected }}
      accessibilityLabel={
        trinket.found
          ? `${trinket.name}, ${trinket.rarity_name}${equipped ? ', equipped' : ''}`
          : `Not found yet, ${trinket.rarity_name}`
      }
      style={({ pressed }) => [styles.cell, selected && styles.selectedCell, pressed && styles.pressed]}>
      {trinket.found && !equipped && GLOWING.has(trinket.rarity) && (
        <View
          style={[
            styles.glow,
            {
              experimental_backgroundImage: `radial-gradient(circle at 50% 70%, ${trinket.color}40 0%, ${trinket.color}00 65%)`,
            },
          ]}
        />
      )}
      <View style={equipped && styles.dim}>
        <TrinketSprite trinket={trinket} scale={3} silhouette={!trinket.found} />
      </View>
      {equipped && (
        <View style={styles.badge}>
          <ThemedText type="label" style={styles.badgeText}>
            Equipped
          </ThemedText>
        </View>
      )}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  frame: {
    padding: Spacing.two,
    borderRadius: Radius.lg + 2,
    experimental_backgroundImage: FRAME,
    backgroundColor: PLANK_FACE,
  },
  case: {
    borderRadius: Radius.md,
    overflow: 'hidden',
    paddingTop: Spacing.three,
    paddingBottom: Spacing.one,
    gap: Spacing.three,
    experimental_backgroundImage: 'linear-gradient(180deg, #1A1C2E 0%, #12141F 100%)',
    backgroundColor: '#14162A',
  },
  row: { flexDirection: 'row', paddingHorizontal: Spacing.two },
  cell: {
    flex: 1,
    height: CELL_HEIGHT,
    alignItems: 'center',
    justifyContent: 'flex-end',
    borderTopLeftRadius: Radius.md,
    borderTopRightRadius: Radius.md,
  },
  selectedCell: { backgroundColor: `${Colors.arc}14` },
  glow: { position: 'absolute', left: 0, right: 0, top: 0, bottom: 0 },
  dim: { opacity: 0.35 },
  badge: {
    position: 'absolute',
    top: Spacing.one,
    alignSelf: 'center',
    paddingHorizontal: 6,
    borderRadius: 4,
    backgroundColor: 'rgba(0, 0, 0, 0.5)',
  },
  badgeText: { color: Colors.textSecondary },
  plankTop: { height: 3, backgroundColor: PLANK_TOP },
  plankFace: {
    height: 11,
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: Spacing.two,
    backgroundColor: PLANK_FACE,
  },
  pipCell: { flex: 1, alignItems: 'center' },
  plankShadow: {
    height: 8,
    experimental_backgroundImage:
      'linear-gradient(180deg, rgba(0, 0, 0, 0.35) 0%, rgba(0, 0, 0, 0) 100%)',
  },
  pressed: { opacity: 0.7 },
});
