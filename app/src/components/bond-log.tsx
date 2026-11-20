import { useCallback } from 'react';
import { StyleSheet, View } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { Card } from '@/components/ui/card';
import { PixelHeart } from '@/components/ui/pixel-heart';
import { PixelPerk } from '@/components/ui/pixel-perk';
import { SectionHeader } from '@/components/ui/section-header';
import { Tag } from '@/components/ui/tag';
import { Colors, Spacing } from '@/constants/theme';
import { useApiData } from '@/hooks/use-api-data';
import { api, type BondLogEntry } from '@/lib/api';
import { timeAgo } from '@/lib/format';

// Tag colors by modifier: skill bonuses in cyan, a personal best in gold, the
// companion's own trait in Bond pink (with the trait star), the rest neutral
const TAG_COLORS: Record<BondLogEntry['tags'][number], string> = {
  solo: Colors.arc,
  deathless: Colors.arc,
  personal_best: Colors.accent,
  perk: Colors.bond,
  first_this_week: Colors.textSecondary,
  joined_midway: Colors.textMuted,
};

// Recent runs that earned this companion Bond, with the math shown - makes the system
// feel fair and teaches what's rewarded (solo, deathless, variety...)
export function BondLog({ companionId, companionName }: { companionId: string; companionName: string }) {
  const fetchLog = useCallback(() => api.bondLog(companionId), [companionId]);
  const log = useApiData(fetchLog);

  return (
    <View style={styles.section}>
      <SectionHeader title="Recent Bond" color={Colors.bond} />
      <Card style={styles.card}>
        {log.data?.length === 0 && (
          <ThemedText type="small" themeColor="textSecondary" style={styles.empty}>
            No runs yet with {companionName} equipped. Lost sectors, campaign missions, exotic
            missions, dungeons and Solo Ops all earn Bond - solo and deathless runs earn more.
          </ThemedText>
        )}
        {log.data?.map((entry, i) => (
          <View key={entry.instance_id} style={[styles.row, i > 0 && styles.separated]}>
            <View style={styles.rowText}>
              <ThemedText type="smallBold">{entry.activity_name}</ThemedText>
              <ThemedText type="small" themeColor="textMuted">
                {timeAgo(entry.period)} · {entry.base_xp} base
              </ThemedText>
              {entry.modifiers.length > 0 && (
                <View style={styles.tags}>
                  {entry.modifiers.map((m, j) => (
                    <Tag
                      key={m.label}
                      label={`${m.label} ×${m.factor}`}
                      color={TAG_COLORS[entry.tags?.[j]] ?? Colors.textSecondary}
                      icon={entry.tags?.[j] === 'perk' ? <PixelPerk /> : undefined}
                    />
                  ))}
                </View>
              )}
            </View>
            <View style={styles.reward}>
              <PixelHeart fill={1} scale={2} />
              <ThemedText type="pixel" themeColor="bond">
                +{entry.xp}
              </ThemedText>
            </View>
          </View>
        ))}
      </Card>
    </View>
  );
}

const styles = StyleSheet.create({
  section: { gap: Spacing.three, marginTop: Spacing.two },
  card: { gap: 0, paddingVertical: Spacing.two },
  empty: { paddingVertical: Spacing.two },
  row: { flexDirection: 'row', alignItems: 'center', gap: Spacing.three, paddingVertical: Spacing.two + 2 },
  separated: { borderTopWidth: 1, borderTopColor: Colors.border },
  rowText: { flex: 1, gap: 3 },
  tags: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.one + 2, marginTop: 3 },
  reward: { flexDirection: 'row', alignItems: 'center', gap: Spacing.one + 2 },
});
