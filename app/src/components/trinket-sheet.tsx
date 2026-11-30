// The sheet that slides up when you tap a display spot on Customize: the same trinket
// card and shelves as the Collections page. Tapping a trinket shows its card; the
// button underneath equips it, or removes the one on this side. Anything equipped is
// greyed out, and one on the other side can't be equipped here. Unfound ones show as
// silhouettes.
import * as Haptics from '@/lib/haptics';
import { router } from 'expo-router';
import { useState } from 'react';
import { Modal, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import Animated, { SlideInDown } from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { ThemedText } from '@/components/themed-text';
import { CARD_RESIZE, TrinketCard } from '@/components/trinket-card';
import { TrinketShelf } from '@/components/trinket-shelf';
import { PillButton } from '@/components/ui/pill-button';
import { Tag } from '@/components/ui/tag';
import { Colors, Radius, Spacing } from '@/constants/theme';
import type { CollectionTrinket, DisplaySpot, Trinket, TrinketDisplay } from '@/lib/api';

type Props = {
  spot: DisplaySpot | null;
  companionName: string;
  display: TrinketDisplay;
  trinkets: CollectionTrinket[];
  onPick: (spot: DisplaySpot, trinket: Trinket) => void;
  onTakeDown: (spot: DisplaySpot) => void;
  onClose: () => void;
};

export function TrinketSheet({
  spot,
  companionName,
  display,
  trinkets,
  onPick,
  onTakeDown,
  onClose,
}: Props) {
  const insets = useSafeAreaInsets();

  // The trinket whose card is showing: whatever's on this side, else the first one you've
  // found. Set while rendering (not in an effect) so the first frame already shows it
  // and nothing jumps as the sheet slides up. While it fades out it keeps the last spot,
  // so the button doesn't flash "Pick a trinket" on the way out.
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [prevSpot, setPrevSpot] = useState<DisplaySpot | null>(null);
  const [lastSpot, setLastSpot] = useState<DisplaySpot | null>(null);
  if (spot !== prevSpot) {
    setPrevSpot(spot);
    if (spot) {
      setLastSpot(spot);
      setSelectedId(display[spot]?.id ?? trinkets.find((t) => t.found)?.id ?? null);
    }
  }
  const shownSpot = spot ?? lastSpot;
  const current = shownSpot ? display[shownSpot] : null;
  const otherSpot: DisplaySpot = shownSpot === 'left' ? 'right' : 'left';
  const onOther = shownSpot ? display[otherSpot] : null;
  const selected = trinkets.find((t) => t.id === selectedId) ?? null;

  const found = trinkets.filter((t) => t.found).length;
  const side = shownSpot === 'left' ? 'left' : 'right';
  const equippedIds = [display.left?.id, display.right?.id].filter((id): id is string => !!id);

  const select = (trinket: CollectionTrinket) => {
    Haptics.selectionAsync();
    setSelectedId(trinket.id);
  };

  let action: { label: string; run?: () => void; danger?: boolean } = { label: 'Pick a trinket' };
  if (shownSpot && selected) {
    if (!selected.found) {
      action = { label: 'Not found yet' };
    } else if (selected.id === current?.id) {
      action = { label: 'Remove', run: () => onTakeDown(shownSpot), danger: true };
    } else if (selected.id === onOther?.id) {
      // Out on the other side already - remove it there first
      action = { label: 'Already equipped' };
    } else {
      action = {
        label: 'Equip',
        run: () => {
          Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
          onPick(shownSpot, selected);
        },
      };
    }
  }

  return (
    <Modal visible={spot !== null} transparent animationType="fade" onRequestClose={onClose}>
      <View style={styles.root}>
        <Pressable
          style={StyleSheet.absoluteFill}
          onPress={onClose}
          accessibilityRole="button"
          accessibilityLabel="Close"
        />
        <Animated.View
          entering={SlideInDown.duration(280)}
          layout={CARD_RESIZE}
          style={[styles.sheet, { paddingBottom: insets.bottom + Spacing.three }]}>
          <View style={styles.grabber} />

          <View style={styles.header}>
            <View style={styles.title}>
              <ThemedText type="subtitle">Trinkets</ThemedText>
              <ThemedText type="small" themeColor="textSecondary">
                For {companionName}&apos;s {side} side
                {current ? ` · showing ${current.name}` : ''}
              </ThemedText>
            </View>
            <Tag label={`${found}/${trinkets.length} found`} color={Colors.accent} />
          </View>

          {selected ? (
            <TrinketCard trinket={selected} />
          ) : (
            <ThemedText type="small" themeColor="textSecondary" style={styles.center}>
              Nothing found yet. Companions bring trinkets home from expeditions.
            </ThemedText>
          )}

          <ScrollView style={styles.scroll} showsVerticalScrollIndicator={false}>
            <TrinketShelf
              items={trinkets}
              selectedId={selectedId}
              onSelect={select}
              equippedIds={equippedIds}
            />
          </ScrollView>

          <View style={styles.footer}>
            <PillButton
              label="View collection"
              variant="ghost"
              onPress={() => {
                onClose();
                router.push('/trinkets');
              }}
              small
            />
            <PillButton
              label={action.label}
              onPress={action.run ?? (() => {})}
              disabled={!action.run}
              variant={action.danger ? 'ghost' : 'primary'}
              color={action.danger ? Colors.danger : undefined}
            />
          </View>
        </Animated.View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(6, 7, 18, 0.6)' },
  sheet: {
    maxHeight: '88%',
    borderTopLeftRadius: Radius.xl,
    borderTopRightRadius: Radius.xl,
    borderWidth: 1,
    borderColor: Colors.border,
    backgroundColor: Colors.background,
    paddingHorizontal: Spacing.three,
    paddingTop: Spacing.two,
    gap: Spacing.three,
  },
  grabber: {
    alignSelf: 'center',
    width: 40,
    height: 5,
    borderRadius: 3,
    backgroundColor: Colors.backgroundSelected,
  },
  header: { flexDirection: 'row', alignItems: 'center', gap: Spacing.three },
  title: { flex: 1, gap: 2 },
  center: { textAlign: 'center' },
  scroll: { flexGrow: 0, flexShrink: 1 },
  footer: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
});
