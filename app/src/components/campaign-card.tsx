import { router } from 'expo-router';
import { SymbolView } from 'expo-symbols';
import { Pressable, StyleSheet, View } from 'react-native';

import { ProgressBar } from '@/components/progress-bar';
import { ThemedText } from '@/components/themed-text';
import { Card } from '@/components/ui/card';
import { Tag } from '@/components/ui/tag';
import { Colors, Spacing } from '@/constants/theme';
import type { Content } from '@/lib/api';
import { countVariant } from '@/lib/progress';

export function CampaignCard({ campaign }: { campaign: Content }) {
  const normal = countVariant(campaign, 'normal');
  const legendary = countVariant(campaign, 'legendary');
  const complete = campaign.total_goals > 0 && campaign.completed_goals === campaign.total_goals;

  // router.push rather than <Link asChild>: Link's slot drops a function style,
  // which silently lost the pressed feedback here
  return (
    <Pressable
      onPress={() => router.push({ pathname: '/activities/campaign/[id]', params: { id: campaign.id } })}
      accessibilityRole="button"
      accessibilityLabel={`${campaign.name}, ${campaign.completed_goals} of ${campaign.total_goals} goals`}
      style={({ pressed }) => pressed && styles.pressed}>
      <Card style={styles.card}>
        <View style={styles.header}>
          <View style={styles.titleBlock}>
            <ThemedText type="heading">{campaign.name}</ThemedText>
            {campaign.expansion && campaign.expansion !== campaign.name && (
              <ThemedText type="small" themeColor="textMuted">
                {campaign.expansion}
              </ThemedText>
            )}
          </View>
          {complete && <Tag label="Complete" color={Colors.accent} />}
          <SymbolView name="chevron.right" size={13} weight="semibold" tintColor={Colors.textMuted} />
        </View>

        <ProgressBar
          value={campaign.completed_goals / Math.max(campaign.total_goals, 1)}
          height={6}
          color={Colors.accent}
        />

        <View style={styles.stats}>
          <VariantStat label="Normal" {...normal} />
          <VariantStat label="Legendary" {...legendary} />
          <View style={styles.spacer} />
          <ThemedText type="small" themeColor="textMuted">
            <ThemedText type="pixel" themeColor="accent">
              {campaign.xp_earned}
            </ThemedText>
            <ThemedText type="pixel" themeColor="textMuted">
              /{campaign.xp_total}
            </ThemedText>{' '}
            XP
          </ThemedText>
        </View>
      </Card>
    </Pressable>
  );
}

function VariantStat({ label, done, total }: { label: string; done: number; total: number }) {
  return (
    <ThemedText type="small" themeColor="textMuted">
      {label}{' '}
      <ThemedText type="pixel" themeColor={done === total && total > 0 ? 'accent' : 'textSecondary'}>
        {done}/{total}
      </ThemedText>
    </ThemedText>
  );
}

const styles = StyleSheet.create({
  pressed: { opacity: 0.7, transform: [{ scale: 0.99 }] },
  card: { gap: Spacing.two + 2 },
  header: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two },
  titleBlock: { flex: 1, gap: 2 },
  stats: { flexDirection: 'row', alignItems: 'baseline', gap: Spacing.three },
  spacer: { flex: 1 },
});
