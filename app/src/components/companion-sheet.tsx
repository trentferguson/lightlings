// The companion picker: a sheet that slides up from Home when you tap the companion's
// name. One row per companion, in the look you last gave it, with what it loves and its
// Bond. Tap one to bring it along. Away and locked companions are shown but can't be
// picked. Dressing a companion up happens on Customize (customize.tsx).
import * as Haptics from 'expo-haptics';
import { useEffect, useState } from 'react';
import { ActivityIndicator, Modal, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import Animated, { SlideInDown } from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Companion } from '@/components/companion';
import { ThemedText } from '@/components/themed-text';
import { PixelHeart } from '@/components/ui/pixel-heart';
import { PixelPerk } from '@/components/ui/pixel-perk';
import { Tag } from '@/components/ui/tag';
import { Colors, Radius, Spacing } from '@/constants/theme';
import { api, type CompanionData } from '@/lib/api';
import { isAway } from '@/lib/expeditions';
import { timeUntil } from '@/lib/format';

type Props = {
  visible: boolean;
  companions: CompanionData[];
  activeId: string | null;
  onClose: () => void;
  onSwapped: () => void;
};

export function CompanionSheet({ visible, companions, activeId, onClose, onSwapped }: Props) {
  const insets = useSafeAreaInsets();
  const [saving, setSaving] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (visible) setError(null);
  }, [visible]);

  const unlocked = companions.filter((c) => c.unlocked).length;

  const choose = async (companion: CompanionData) => {
    if (saving) return;
    setSaving(companion.id);
    setError(null);
    try {
      await api.setActiveCompanion({ companion_id: companion.id });
      Haptics.selectionAsync();
      onSwapped();
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(null);
    }
  };

  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onClose}>
      <View style={styles.root}>
        <Pressable
          style={StyleSheet.absoluteFill}
          onPress={onClose}
          accessibilityRole="button"
          accessibilityLabel="Close"
        />
        <Animated.View
          entering={SlideInDown.duration(280)}
          style={[styles.sheet, { paddingBottom: insets.bottom + Spacing.three }]}>
          <View style={styles.grabber} />
          <View style={styles.header}>
            <View style={styles.title}>
              <ThemedText type="subtitle">Swap companion</ThemedText>
              <ThemedText type="small" themeColor="textSecondary">
                <ThemedText type="pixel" themeColor="text">
                  {unlocked}/{companions.length}
                </ThemedText>{' '}
                unlocked
              </ThemedText>
            </View>
            <Pressable onPress={onClose} hitSlop={10} accessibilityRole="button">
              <ThemedText type="smallBold" themeColor="arc">
                Done
              </ThemedText>
            </Pressable>
          </View>

          {error && (
            <ThemedText type="small" themeColor="danger">
              {error}
            </ThemedText>
          )}

          <ScrollView style={styles.list} showsVerticalScrollIndicator={false}>
            <View style={styles.rows}>
              {companions.map((companion) => (
                <CompanionRow
                  key={companion.id}
                  companion={companion}
                  active={companion.id === activeId}
                  saving={saving === companion.id}
                  onPress={() => choose(companion)}
                />
              ))}
            </View>
          </ScrollView>
        </Animated.View>
      </View>
    </Modal>
  );
}

function CompanionRow({
  companion,
  active,
  saving,
  onPress,
}: {
  companion: CompanionData;
  active: boolean;
  saving: boolean;
  onPress: () => void;
}) {
  const look = companion.variants.find((v) => v.id === companion.look);
  const away = isAway(companion);
  const locked = !companion.unlocked;

  return (
    <Pressable
      onPress={onPress}
      disabled={locked || active || away || saving}
      accessibilityRole="button"
      accessibilityState={{ selected: active, disabled: locked || away }}
      accessibilityLabel={
        locked
          ? `Locked companion, unlocks at level ${companion.unlock_level}`
          : away
            ? `${companion.name}, away on an expedition`
            : `${companion.name}${active ? ', with you' : ''}`
      }
      style={({ pressed }) => [
        styles.row,
        active && styles.activeRow,
        (away || locked) && styles.dimRow,
        pressed && styles.pressed,
      ]}>
      <View style={styles.portrait}>
        <Companion
          companion={companion}
          variant={locked ? undefined : look}
          scale={1}
          silhouette={locked ? Colors.backgroundSelected : undefined}
          // Only the one with you moves - seven animated sprites made the sheet slow to open
          still={!active}
        />
        {saving && (
          <View style={styles.saving}>
            <ActivityIndicator color={Colors.text} />
          </View>
        )}
      </View>

      <View style={styles.meta}>
        <ThemedText type="heading">{locked ? '???' : companion.name}</ThemedText>
        {companion.loves && (
          <View style={styles.loves}>
            <PixelPerk />
            <ThemedText type="small" themeColor="bond" numberOfLines={1} style={styles.shrink}>
              Loves {companion.loves.toLowerCase()}
            </ThemedText>
          </View>
        )}
      </View>

      <View style={styles.side}>
        {locked ? (
          <View style={styles.levelChip}>
            <ThemedText type="label" themeColor="accent" style={styles.levelChipLabel}>
              LV
            </ThemedText>
            <ThemedText type="pixel" themeColor="accent">
              {companion.unlock_level}
            </ThemedText>
          </View>
        ) : (
          <>
            <View style={styles.bond}>
              <PixelHeart fill={1} scale={2} />
              <ThemedText type="pixel" themeColor="bond">
                {companion.bond.level}
              </ThemedText>
            </View>
            {active ? (
              <Tag label="With you" color={Colors.arc} />
            ) : away ? (
              <Tag label={`Away · ${timeUntil(companion.away_until!)}`} color={Colors.accent} />
            ) : null}
          </>
        )}
      </View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(6, 7, 18, 0.6)' },
  sheet: {
    maxHeight: '80%',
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
  list: { flexGrow: 0 },
  rows: { gap: Spacing.two },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.three - 4,
    padding: Spacing.two,
    borderRadius: Radius.lg,
    borderWidth: 1,
    borderColor: Colors.border,
    backgroundColor: Colors.backgroundElement,
  },
  activeRow: { borderColor: Colors.arc, borderWidth: 2 },
  dimRow: { opacity: 0.55 },
  portrait: {
    width: 72,
    height: 72,
    borderRadius: Radius.md,
    alignItems: 'center',
    justifyContent: 'center',
    overflow: 'hidden',
    experimental_backgroundImage:
      'radial-gradient(circle at 50% 60%, rgba(130, 219, 255, 0.14) 0%, rgba(27, 32, 64, 0.9) 70%)',
    backgroundColor: '#1A1D33',
  },
  saving: {
    position: 'absolute',
    top: 0,
    left: 0,
    right: 0,
    bottom: 0,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: 'rgba(16, 18, 29, 0.5)',
  },
  meta: { flex: 1, gap: 2, minWidth: 0 },
  loves: { flexDirection: 'row', alignItems: 'center', gap: Spacing.one + 2 },
  shrink: { flexShrink: 1 },
  side: { alignItems: 'flex-end', gap: Spacing.one + 2 },
  bond: { flexDirection: 'row', alignItems: 'center', gap: Spacing.one + 2 },
  levelChip: {
    flexDirection: 'row',
    alignItems: 'baseline',
    gap: 3,
    paddingHorizontal: Spacing.two,
    paddingVertical: 2,
    borderRadius: Radius.sm,
    borderWidth: 1,
    borderColor: `${Colors.accent}66`,
    backgroundColor: `${Colors.accent}14`,
  },
  levelChipLabel: { fontSize: 9, lineHeight: 12 },
  pressed: { opacity: 0.7 },
});
