// Shown on Customize once a companion reaches max Bond: start its hearts over
// for a gold star. Skins stay unlocked, and the first prestige unlocks a second
// display spot. Two taps (Prestige, then Confirm) since the hearts reset.
import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { Card } from '@/components/ui/card';
import { PillButton } from '@/components/ui/pill-button';
import { PixelStar } from '@/components/ui/pixel-star';
import { Colors, Spacing } from '@/constants/theme';
import type { CompanionData } from '@/lib/api';

type Props = {
  companion: CompanionData;
  busy: boolean;
  onPrestige: () => void;
};

export function PrestigeCard({ companion, busy, onPrestige }: Props) {
  const [confirming, setConfirming] = useState(false);
  const first = companion.bond.prestige === 0;
  const name = companion.name;

  return (
    <Card style={styles.card}>
      <View style={styles.header}>
        <PixelStar scale={3} color={Colors.accent} />
        <ThemedText type="heading">Prestige {name}</ThemedText>
      </View>
      <ThemedText type="small" themeColor="textSecondary">
        {confirming
          ? `${name}'s hearts go back to Bond 1. Skins stay unlocked. Ready?`
          : first
            ? `Max Bond! Start ${name}'s hearts over to earn a gold star and a second display spot. Skins stay unlocked.`
            : `Max Bond again! Start ${name}'s hearts over for another gold star. Skins stay unlocked.`}
      </ThemedText>
      <View style={styles.buttons}>
        {confirming ? (
          <>
            <PillButton label="Not yet" variant="ghost" onPress={() => setConfirming(false)} small />
            <PillButton
              label="Prestige"
              busy={busy}
              onPress={() => {
                setConfirming(false);
                onPrestige();
              }}
              small
            />
          </>
        ) : (
          <PillButton label="Prestige" onPress={() => setConfirming(true)} small />
        )}
      </View>
    </Card>
  );
}

const styles = StyleSheet.create({
  card: { gap: Spacing.two + 2, borderColor: `${Colors.accent}66` },
  header: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two + 2 },
  buttons: { flexDirection: 'row', justifyContent: 'flex-end', gap: Spacing.two },
});
