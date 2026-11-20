import { SymbolView } from 'expo-symbols';
import { StyleSheet, View } from 'react-native';

import { ProgressBar } from '@/components/progress-bar';
import { ThemedText } from '@/components/themed-text';
import { Card } from '@/components/ui/card';
import { PillButton } from '@/components/ui/pill-button';
import { PixelHeart } from '@/components/ui/pixel-heart';
import { SectionHeader } from '@/components/ui/section-header';
import { Colors, Spacing } from '@/constants/theme';
import type { BountiesResponse, Bounty } from '@/lib/api';

type Props = {
  data: BountiesResponse;
  claimingId: string | null;
  onClaim: (bounty: Bounty) => void;
};

function resetsIn(weekEnd: string, now: Date = new Date()): string {
  const hours = Math.max(0, Math.round((new Date(weekEnd).getTime() - now.getTime()) / 3_600_000));
  const days = Math.floor(hours / 24);
  return days ? `${days}d ${hours % 24}h` : `${hours}h`;
}

export function BountiesCard({ data, claimingId, onClaim }: Props) {
  return (
    <>
      <SectionHeader
        plain
        title="Weekly bounties"
        right={
          <ThemedText type="small" themeColor="textMuted">
            Resets in {resetsIn(data.week_end)}
          </ThemedText>
        }
      />
      <Card>
        {data.bounties.map((bounty, i) => (
          <View key={bounty.id} style={i > 0 && styles.separated}>
            <BountyRow
              bounty={bounty}
              claiming={claimingId === bounty.id}
              onClaim={() => onClaim(bounty)}
            />
          </View>
        ))}
      </Card>
    </>
  );
}

function BountyRow({ bounty, claiming, onClaim }: { bounty: Bounty; claiming: boolean; onClaim: () => void }) {
  const claimable = bounty.complete && !bounty.claimed;

  return (
    <View style={[styles.row, bounty.claimed && styles.claimed]}>
      <View style={styles.rowText}>
        <View style={styles.titleLine}>
          <View style={styles.nameGroup}>
            <ThemedText type="smallBold" style={styles.name}>
              {bounty.name}
            </ThemedText>
            {bounty.claimed && (
              <SymbolView
                name={{ ios: 'checkmark.circle.fill', android: 'check_circle', web: 'check_circle' }}
                size={15}
                tintColor={Colors.accent}
                accessibilityLabel="Claimed"
              />
            )}
          </View>
          <View style={styles.reward} accessible accessibilityLabel={`${bounty.bond_xp} Bond`}>
            <PixelHeart fill={1} scale={2} />
            <ThemedText type="pixel" themeColor="bond">
              +{bounty.bond_xp}
            </ThemedText>
          </View>
        </View>
        <ThemedText type="small" themeColor="textSecondary">
          {bounty.description}
        </ThemedText>
        {/* The bottom line carries progress or the Claim button, so the title and reward
            above always span the full width and line up */}
        {!bounty.claimed && (
          <View style={styles.progressLine}>
            {claimable ? (
              <>
                <ThemedText type="smallBold" themeColor="accent" style={styles.progressBar}>
                  Complete!
                </ThemedText>
                <PillButton label="Claim" onPress={onClaim} busy={claiming} small />
              </>
            ) : (
              <>
                <View style={styles.progressBar}>
                  <ProgressBar value={bounty.progress / bounty.count} height={8} color={Colors.accent} />
                </View>
                <ThemedText type="pixel" themeColor="textSecondary">
                  {bounty.progress}/{bounty.count}
                </ThemedText>
              </>
            )}
          </View>
        )}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  separated: {
    borderTopWidth: 1,
    borderTopColor: Colors.border,
    paddingTop: Spacing.three,
  },
  row: { flexDirection: 'row', alignItems: 'center', gap: Spacing.three },
  claimed: { opacity: 0.5 },
  rowText: { flex: 1, gap: Spacing.half },
  titleLine: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'baseline',
    gap: Spacing.two,
  },
  nameGroup: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: Spacing.one + 2 },
  name: { flexShrink: 1 },
  reward: { flexDirection: 'row', alignItems: 'center', gap: Spacing.one + 2 },
  progressLine: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.two + 2,
    marginTop: Spacing.one + 2,
  },
  progressBar: { flex: 1 },
});
