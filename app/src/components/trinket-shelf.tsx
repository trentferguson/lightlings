// Trinkets on wooden shelves in a little cabinet - the Collections page, and the
// sheet you pick display trinkets from on Customize. Each shelf holds four, with
// a rarity pip on the plank's front under each one.
import { Pressable, StyleSheet, View } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { TrinketSprite } from '@/components/trinket-sprite';
import { PixelDiamond } from '@/components/ui/pixel-diamond';
import { Colors, Radius, Spacing } from '@/constants/theme';
import type { CollectionTrinket } from '@/lib/api';

const PER_SHELF = 4;
// Every sprite gets the biggest whole-pixel scale that fits this box, so small ones don't look tiny
const SPRITE_BOX = 62;
const CELL_HEIGHT = SPRITE_BOX + 10;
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
                  {trinket &&
                    (trinket.id === selectedId ? (
                      <View style={styles.pipRing}>
                        <View style={[styles.pipInRing, { backgroundColor: pipColor(trinket) }]} />
                      </View>
                    ) : (
                      <PixelDiamond size={5} color={pipColor(trinket)} />
                    ))}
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

function pipColor(trinket: CollectionTrinket) {
  return trinket.found ? trinket.color : PLANK_PIP_EMPTY;
}

function spriteScale(trinket: CollectionTrinket) {
  return Math.max(2, Math.floor(SPRITE_BOX / Math.max(trinket.width, trinket.height)));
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
  const scale = spriteScale(trinket);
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
              experimental_backgroundImage: `radial-gradient(circle at 50% 75%, ${trinket.color}55 0%, ${trinket.color}00 62%)`,
            },
          ]}
        />
      )}
      <View style={equipped && styles.dim}>
        <TrinketSprite trinket={trinket} scale={scale} silhouette={!trinket.found} />
      </View>
      {trinket.found ? (
        <View style={[styles.contactShadow, { width: Math.round(trinket.width * scale * 0.8) }]} />
      ) : (
        <View style={styles.shadowGap} />
      )}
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
    padding: 6,
    borderRadius: Radius.lg,
    experimental_backgroundImage: FRAME,
    backgroundColor: PLANK_FACE,
  },
  case: {
    borderRadius: Radius.md,
    overflow: 'hidden',
    paddingTop: Spacing.two,
    paddingBottom: 2,
    gap: Spacing.one,
    experimental_backgroundImage: 'linear-gradient(180deg, #1A1C2E 0%, #12141F 100%)',
    backgroundColor: '#14162A',
  },
  row: { flexDirection: 'row', paddingHorizontal: Spacing.one },
  cell: {
    flex: 1,
    height: CELL_HEIGHT,
    alignItems: 'center',
    justifyContent: 'flex-end',
    borderTopLeftRadius: Radius.md,
    borderTopRightRadius: Radius.md,
  },
  selectedCell: {
    experimental_backgroundImage: `linear-gradient(180deg, ${Colors.arc}00 0%, ${Colors.arc}24 100%)`,
  },
  glow: { position: 'absolute', left: 0, right: 0, top: 0, bottom: 0 },
  dim: { opacity: 0.35 },
  contactShadow: {
    height: 4,
    marginTop: -2,
    borderRadius: 2,
    backgroundColor: 'rgba(0, 0, 0, 0.45)',
  },
  shadowGap: { height: 2 },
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
    height: 10,
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: Spacing.one,
    backgroundColor: PLANK_FACE,
  },
  pipCell: { flex: 1, alignItems: 'center' },
  pipRing: {
    width: 10,
    height: 10,
    borderWidth: 1,
    borderColor: Colors.arc,
    alignItems: 'center',
    justifyContent: 'center',
    transform: [{ rotate: '45deg' }],
  },
  pipInRing: { width: 5, height: 5 },
  plankShadow: {
    height: 6,
    experimental_backgroundImage:
      'linear-gradient(180deg, rgba(0, 0, 0, 0.35) 0%, rgba(0, 0, 0, 0) 100%)',
  },
  pressed: { opacity: 0.7 },
});
