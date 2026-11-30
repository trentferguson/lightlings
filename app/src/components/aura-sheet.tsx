// The aura picker on Customize: a half-height sheet over the bottom of the screen, so the
// big preview above it stays in view. Tapping an aura you've earned wears it at once;
// tapping a locked one tries it on in the preview until you close the sheet. Tiles show
// only the effect (the preview shows it on the companion), moving: a still aura is hard to
// tell apart.
import * as Haptics from '@/lib/haptics';
import { useMemo } from 'react';
import { Modal, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import Animated, { SlideInDown, useReducedMotion } from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useClock } from '@/components/companion';
import { AuraLayer } from '@/components/companion-aura';
import { ThemedText } from '@/components/themed-text';
import { Card } from '@/components/ui/card';
import { PillButton } from '@/components/ui/pill-button';
import { Tag } from '@/components/ui/tag';
import { Colors, Radius, Spacing } from '@/constants/theme';
import type { Aura, CompanionData } from '@/lib/api';
import { AURA_KINDS, AURA_PAD, type AuraGeometry, auraGeometry, STILL_MS } from '@/lib/auras';

const TILE_SCALE = 0.75;
// Below the companion's 15: a dozen tiles redraw on every tick
const TILE_FPS = 10;
export const ROW_FPS = 15;

type Props = {
  visible: boolean;
  companion: CompanionData;
  auras: Aura[];
  wornId: string | null;
  tryingId: string | null;
  // null takes it off
  onWear: (aura: Aura | null) => void;
  onTry: (id: string | null) => void;
  onClose: () => void;
};

export function AuraSheet({
  visible,
  companion,
  auras,
  wornId,
  tryingId,
  onWear,
  onTry,
  onClose,
}: Props) {
  const insets = useSafeAreaInsets();
  const geometry = useAuraGeometry(companion);
  const unlocked = auras.filter((a) => a.unlocked).length;
  // One clock for every tile, running only while the sheet is open
  const reduceMotion = useReducedMotion();
  const t = useClock(visible && !reduceMotion, TILE_FPS);

  const press = (aura: Aura | null) => {
    if (aura && !aura.unlocked) {
      Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);
      onTry(tryingId === aura.id ? null : aura.id);
    } else if ((aura?.id ?? null) === wornId) {
      if (tryingId) onTry(null);
    } else {
      onWear(aura);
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
          style={[styles.sheet, { paddingBottom: insets.bottom + Spacing.two }]}>
          <View style={styles.grabber} />
          <View style={styles.header}>
            <View style={styles.title}>
              <ThemedText type="subtitle">Auras</ThemedText>
              <ThemedText type="small" themeColor="textSecondary">
                Any companion can wear one you&apos;ve earned. Tap a locked one to try it on.
              </ThemedText>
            </View>
            <Tag label={`${unlocked}/${auras.length}`} color={Colors.void} />
          </View>

          <ScrollView style={styles.scroll} showsVerticalScrollIndicator={false}>
            <View style={styles.grid}>
              <Tile
                t={t}
                geometry={geometry}
                aura={null}
                wearing={wornId === null && !tryingId}
                tryingOn={false}
                onPress={() => press(null)}
              />
              {auras.map((aura) => (
                <Tile
                  key={aura.id}
                  t={t}
                  geometry={geometry}
                  aura={aura}
                  wearing={aura.id === wornId && !tryingId}
                  tryingOn={aura.id === tryingId}
                  onPress={() => press(aura)}
                />
              ))}
            </View>
          </ScrollView>

          <View style={styles.footer}>
            <PillButton label="Done" onPress={onClose} small />
          </View>
        </Animated.View>
      </View>
    </Modal>
  );
}

function Tile({
  t,
  geometry,
  aura,
  wearing,
  tryingOn,
  onPress,
}: {
  t: number;
  geometry: AuraGeometry & { width: number; height: number };
  aura: Aura | null;
  wearing: boolean;
  tryingOn: boolean;
  onPress: () => void;
}) {
  const name = aura?.name ?? 'None';
  const lock = aura && !aura.unlocked ? (aura.unlock_label ?? 'Locked') : null;
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected: wearing }}
      accessibilityLabel={
        lock
          ? `${name}, unlocks with ${lock}. Tap to try it on.`
          : `${name}${wearing ? ', wearing' : ''}`
      }
      style={({ pressed }) => [styles.cell, pressed && styles.pressed]}>
      <Card style={[styles.tile, wearing && styles.wearing, tryingOn && styles.trying]}>
        <View style={lock !== null && styles.locked}>
          {aura ? (
            <AuraSwatch t={t} geometry={geometry} aura={aura} scale={TILE_SCALE} />
          ) : (
            <View
              style={[
                styles.noneBox,
                {
                  width: (geometry.width + AURA_PAD * 2) * TILE_SCALE,
                  height: (geometry.height + AURA_PAD * 2) * TILE_SCALE,
                },
              ]}>
              <View style={styles.noneRing} />
            </View>
          )}
        </View>
        <ThemedText
          type="small"
          themeColor={wearing ? 'arc' : lock ? 'textSecondary' : 'text'}
          numberOfLines={1}
          style={styles.name}>
          {name}
        </ThemedText>
        <ThemedText
          type="label"
          themeColor={wearing ? 'arc' : tryingOn ? 'accent' : 'textMuted'}
          numberOfLines={1}
          style={styles.state}>
          {wearing ? 'Wearing' : tryingOn ? 'Trying on' : (lock ?? ' ')}
        </ThemedText>
      </Card>
    </Pressable>
  );
}

// The companion's shape, which effects like the outline and afterimage are drawn from
export function useAuraGeometry(companion: CompanionData) {
  return useMemo(() => {
    const idle = companion.frames.find((f) => f.name === 'idle') ?? companion.frames[0];
    return {
      ...auraGeometry(idle.rows, companion.head, companion.palette),
      width: companion.width,
      height: companion.height,
    };
  }, [companion.frames, companion.head, companion.palette, companion.width, companion.height]);
}

// An aura on its own at time t (from useClock), in a box that includes the room it draws
// into around the sprite
export function AuraSwatch({
  t = STILL_MS,
  geometry,
  aura,
  scale,
}: {
  t?: number;
  geometry: AuraGeometry & { width: number; height: number };
  aura: Aura;
  scale: number;
}) {
  const frame = useMemo(
    () => AURA_KINDS[aura.kind]?.(t, geometry, aura.colors) ?? null,
    [t, aura.kind, aura.colors, geometry],
  );
  const { width, height } = geometry;
  return (
    <View
      style={{
        width: (width + AURA_PAD * 2) * scale,
        height: (height + AURA_PAD * 2) * scale,
      }}>
      {frame && (
        <View
          style={{
            position: 'absolute',
            left: AURA_PAD * scale,
            top: AURA_PAD * scale,
            width: width * scale,
            height: height * scale,
          }}>
          <AuraLayer pixels={frame.back} width={width} height={height} scale={scale} />
          <AuraLayer pixels={frame.front} width={width} height={height} scale={scale} />
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  // Lighter than the other sheets' backdrop: the preview behind is the point
  root: {
    flex: 1,
    justifyContent: 'flex-end',
    backgroundColor: 'rgba(6, 7, 18, 0.25)',
  },
  sheet: {
    // Kept to the bottom half so the preview at the top of Customize stays visible
    maxHeight: '50%',
    borderTopLeftRadius: Radius.xl,
    borderTopRightRadius: Radius.xl,
    borderWidth: 1,
    borderColor: Colors.border,
    backgroundColor: Colors.background,
    paddingHorizontal: Spacing.three,
    paddingTop: Spacing.two,
    gap: Spacing.two,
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
  scroll: { flexGrow: 0, flexShrink: 1 },
  // Each cell carries its own padding as the gap (see customize.tsx's grid)
  grid: { flexDirection: 'row', flexWrap: 'wrap', marginHorizontal: -3 },
  cell: { width: '25%', padding: 3 },
  tile: {
    alignItems: 'center',
    gap: 2,
    paddingVertical: Spacing.one + 2,
    paddingHorizontal: 2,
  },
  wearing: { borderColor: Colors.arc, borderWidth: 2 },
  trying: { borderColor: Colors.accent, borderWidth: 2 },
  locked: { opacity: 0.45 },
  name: { fontSize: 12, lineHeight: 16, maxWidth: '100%' },
  state: { fontSize: 9, lineHeight: 12 },
  noneBox: { alignItems: 'center', justifyContent: 'center' },
  noneRing: {
    width: 30,
    height: 30,
    borderRadius: 15,
    borderWidth: 1,
    borderStyle: 'dashed',
    borderColor: 'rgba(236, 234, 244, 0.25)',
  },
  footer: { flexDirection: 'row', justifyContent: 'flex-end' },
  pressed: { opacity: 0.7 },
});
