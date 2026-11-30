// "You" in one block: your name with a small gold level chip, then the title you're
// wearing (from a seal - tap it for the Triumphs tab) beside the sync freshness. The
// chip is also your XP bar: it fills with gold toward the next level, and tapping it
// says how much is left. There's no full-width bar on purpose - the companion's pink
// Bond hearts below are the only bar on screen. Gold = the player; pink = the companion.
import { type Href, router } from 'expo-router';
import { SymbolView } from 'expo-symbols';
import { useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, View } from 'react-native';
import Animated, { FadeIn, FadeOut } from 'react-native-reanimated';

import { ThemedText } from '@/components/themed-text';
import { SealGlyph } from '@/components/ui/seal-emblem';
import { Colors, Radius, Spacing } from '@/constants/theme';
import type { Level, TitleInfo } from '@/lib/api';
import { timeAgo } from '@/lib/format';

const TIP_MS = 2500;

type Props = {
  name: string;
  lastSynced: string | null;
  level?: Level;
  syncing: boolean;
  onSync: () => void;
  title?: TitleInfo | null;
  onSettings?: () => void;
  // Shown in place of "Synced 5m ago" while a manual sync runs and briefly after
  status?: SyncStatus | null;
};

export type SyncStatus = { text: string; tone: 'progress' | 'done' | 'error' };

export function PlayerBanner({
  name,
  lastSynced,
  level,
  syncing,
  onSync,
  title,
  onSettings,
  status = null,
}: Props) {
  const progress = level?.xp_for_next_level
    ? Math.min(1, level.xp_into_level / level.xp_for_next_level)
    : 0;
  const remaining = level ? level.xp_for_next_level - level.xp_into_level : 0;
  const tip = level ? `${remaining.toLocaleString()} XP to level ${level.level + 1}` : null;

  const [showTip, setShowTip] = useState(false);
  useEffect(() => {
    if (!showTip) return;
    const id = setTimeout(() => setShowTip(false), TIP_MS);
    return () => clearTimeout(id);
  }, [showTip]);

  return (
    <View style={styles.container}>
      <View style={styles.nameRow}>
        <View style={styles.identity}>
          <ThemedText type="subtitle" numberOfLines={1} style={styles.name}>
            {name}
          </ThemedText>
          <View>
            <Pressable
              onPress={() => setShowTip((v) => !v)}
              disabled={!level}
              hitSlop={8}
              accessibilityRole="button"
              accessibilityLabel={level ? `Level ${level.level}, ${tip}` : 'Level loading'}
              style={({ pressed }) => [styles.badge, pressed && styles.pressedSoft]}>
              <View style={[styles.badgeFill, { width: `${progress * 100}%` }]} />
              <ThemedText type="label" themeColor="accent" style={styles.badgeLabel}>
                RANK
              </ThemedText>
              <ThemedText type="pixel" themeColor="accent" style={styles.badgeNumber}>
                {level?.level ?? '-'}
              </ThemedText>
            </Pressable>
            {showTip && tip && (
              <Animated.View
                entering={FadeIn.duration(150)}
                exiting={FadeOut.duration(150)}
                pointerEvents="none"
                style={styles.tipAnchor}>
                <View style={styles.tip}>
                  <ThemedText type="small" themeColor="text" numberOfLines={1}>
                    {tip}
                  </ThemedText>
                </View>
              </Animated.View>
            )}
          </View>
        </View>
        <Pressable
          onPress={onSync}
          disabled={syncing}
          hitSlop={8}
          accessibilityRole="button"
          accessibilityLabel={syncing ? 'Syncing' : 'Sync now'}
          style={({ pressed }) => [styles.syncButton, pressed && styles.pressed]}>
          {syncing ? (
            <ActivityIndicator size="small" color={Colors.arc} />
          ) : (
            <SymbolView
              name={
                status?.tone === 'done'
                  ? { ios: 'checkmark', android: 'check', web: 'check' }
                  : { ios: 'arrow.triangle.2.circlepath', android: 'sync', web: 'sync' }
              }
              size={15}
              weight="bold"
              tintColor={Colors.arc}
            />
          )}
        </Pressable>
        {onSettings && (
          <Pressable
            onPress={onSettings}
            hitSlop={8}
            accessibilityRole="button"
            accessibilityLabel="Settings"
            style={({ pressed }) => [styles.syncButton, pressed && styles.pressed]}>
            <SymbolView
              name={{ ios: 'gearshape', android: 'settings', web: 'settings' }}
              size={15}
              weight="bold"
              tintColor={Colors.arc}
            />
          </Pressable>
        )}
      </View>

      <View style={styles.subRow}>
        {/* Your title, in its seal's color. Without one, a quiet pointer to where
            titles come from. */}
        <Pressable
          // The tab's real URL; generated route types spell it /triumphs/index
          onPress={() => router.navigate('/triumphs' as Href)}
          hitSlop={6}
          accessibilityRole="button"
          accessibilityLabel={title ? `Title: ${title.title}. Open Triumphs` : 'No title yet. Open Triumphs'}
          style={({ pressed }) => [styles.title, pressed && styles.pressedSoft]}>
          {title ? (
            <>
              <SealGlyph art={title.art} color={title.color} />
              <ThemedText type="smallBold" numberOfLines={1} style={{ color: title.color }}>
                {title.title}
              </ThemedText>
            </>
          ) : (
            <ThemedText type="small" themeColor="textMuted" numberOfLines={1}>
              No title yet · see Triumphs
            </ThemedText>
          )}
          <ThemedText type="small" themeColor="textMuted">
            ›
          </ThemedText>
        </Pressable>

        {/* A manual sync's progress and result take over this spot for a moment, so
            nothing else on the page moves */}
        <Animated.View
          key={status ? `${status.tone}:${status.text}` : 'synced'}
          entering={FadeIn.duration(200)}
          style={styles.syncStatus}
          accessibilityLiveRegion="polite">
          {status?.tone === 'done' ? (
            <SymbolView
              name={{ ios: 'checkmark', android: 'check', web: 'check' }}
              size={11}
              weight="bold"
              tintColor={Colors.arc}
            />
          ) : (
            <View
              style={[
                styles.syncDot,
                {
                  backgroundColor:
                    status?.tone === 'error'
                      ? Colors.danger
                      : status || lastSynced
                        ? Colors.arc
                        : Colors.textMuted,
                },
              ]}
            />
          )}
          <ThemedText
            type="small"
            numberOfLines={1}
            themeColor={status?.tone === 'error' ? 'danger' : status?.tone === 'done' ? 'arc' : 'textMuted'}>
            {status ? status.text : `Synced ${timeAgo(lastSynced)}`}
          </ThemedText>
        </Animated.View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { gap: Spacing.two, paddingHorizontal: Spacing.one },
  // Above the title row, so the XP tip can hang over it
  nameRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two, zIndex: 1 },
  identity: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: Spacing.two + 2 },
  name: { flexShrink: 1 },
  badge: {
    flexDirection: 'row',
    alignItems: 'baseline',
    gap: 3,
    paddingHorizontal: Spacing.two,
    paddingVertical: 3,
    borderRadius: Radius.sm,
    borderWidth: 1,
    borderColor: `${Colors.accent}66`,
    backgroundColor: `${Colors.accent}14`,
    overflow: 'hidden',
  },
  badgeFill: {
    position: 'absolute',
    left: 0,
    top: 0,
    bottom: 0,
    backgroundColor: `${Colors.accent}40`,
  },
  badgeLabel: { fontSize: 9, lineHeight: 12 },
  badgeNumber: { fontSize: 20, lineHeight: 22 },
  // Hangs under the chip, over the title row. The anchor is wider than the chip so
  // the bubble inside can size to its text instead of being squeezed to chip width.
  tipAnchor: {
    position: 'absolute',
    top: '100%',
    left: 0,
    width: 260,
    marginTop: Spacing.one + 2,
    alignItems: 'flex-start',
  },
  tip: {
    paddingHorizontal: Spacing.two,
    paddingVertical: Spacing.one,
    borderRadius: Radius.sm,
    borderWidth: 1,
    borderColor: `${Colors.accent}66`,
    backgroundColor: Colors.backgroundElement,
  },
  syncButton: {
    width: 34,
    height: 34,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: Radius.pill,
    borderWidth: 1,
    borderColor: `${Colors.arc}55`,
    backgroundColor: `${Colors.arc}12`,
  },
  pressed: { opacity: 0.6, transform: [{ scale: 0.94 }] },
  pressedSoft: { opacity: 0.6 },
  subRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    gap: Spacing.two,
    marginTop: -2,
  },
  title: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two, flexShrink: 1 },
  syncStatus: { flexDirection: 'row', alignItems: 'center', gap: Spacing.one + 2, flexShrink: 1 },
  syncDot: { width: 6, height: 6 },
});
