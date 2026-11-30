import { StyleSheet, View } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { PixelHeart } from '@/components/ui/pixel-heart';
import { PixelStar } from '@/components/ui/pixel-star';
import { Colors, Spacing } from '@/constants/theme';
import type { Bond } from '@/lib/api';

// One heart per Bond level (matches max_level in content/bond/bond.yaml)
export const MAX_BOND = 10;

// Bond as friendship hearts: one per level reached, the next one filling as Bond is
// earned. A full row reads as "maxed". A prestiged companion's hearts start over, with
// a gold star counting prestiges. `inline` (Customize) puts the count beside the hearts
// as a bare number instead of a sentence underneath, to keep that area short.
export function BondHearts({
  bond,
  center = false,
  inline = false,
  spread = false,
  showPrestige = true,
}: {
  bond: Bond;
  center?: boolean;
  inline?: boolean;
  // With inline: hearts at the start, the count at the far end (the Home card)
  spread?: boolean;
  // Off where the star is shown elsewhere (Home has it by the name), so the row fits
  showPrestige?: boolean;
}) {
  const atMax = bond.xp_for_next_level === null;
  const progress = atMax ? 0 : bond.xp_into_level / (bond.xp_for_next_level ?? 1);
  const label = `Bond level ${bond.level} of ${MAX_BOND}${
    bond.prestige ? `, prestige ${bond.prestige}` : ''
  }`;

  if (inline) {
    return (
      <View
        style={[styles.inline, spread && styles.spread]}
        accessible
        accessibilityLabel={`${label}, ${
          atMax ? 'max Bond' : `${bond.xp_into_level} of ${bond.xp_for_next_level} to the next heart`
        }`}>
        <HeartRow bond={bond} progress={progress} showPrestige={showPrestige} />
        <ThemedText type="pixel" themeColor="bond">
          {atMax ? 'Max' : `${bond.xp_into_level}/${bond.xp_for_next_level}`}
        </ThemedText>
      </View>
    );
  }

  return (
    <View style={[styles.bond, center && styles.center]} accessible accessibilityLabel={label}>
      <HeartRow bond={bond} progress={progress} showPrestige={showPrestige} />
      <ThemedText type="small" themeColor="textSecondary">
        {atMax ? (
          'Max Bond - you two are inseparable'
        ) : (
          <>
            <ThemedText type="pixel" themeColor="bond">
              {bond.xp_into_level}/{bond.xp_for_next_level}
            </ThemedText>{' '}
            Bond to the next heart
          </>
        )}
      </ThemedText>
    </View>
  );
}

// The gold star and how many times this companion has been prestiged
export function PrestigeStar({ prestige }: { prestige: number }) {
  return (
    <View style={styles.prestige}>
      <PixelStar scale={2} color={Colors.accent} />
      <ThemedText type="pixel" themeColor="accent">
        {prestige}
      </ThemedText>
    </View>
  );
}

function HeartRow({ bond, progress, showPrestige }: { bond: Bond; progress: number; showPrestige: boolean }) {
  return (
    <View style={styles.hearts}>
      {showPrestige && bond.prestige > 0 && (
        <View style={styles.prestigeGap}>
          <PrestigeStar prestige={bond.prestige} />
        </View>
      )}
      {Array.from({ length: MAX_BOND }, (_, i) => (
        <PixelHeart key={i} fill={i < bond.level ? 1 : i === bond.level ? progress : 0} />
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  bond: { gap: Spacing.two },
  center: { alignItems: 'center' },
  // Wraps the count under the hearts if a prestige star makes the row too wide
  inline: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'center',
    alignItems: 'center',
    columnGap: Spacing.two,
    rowGap: Spacing.one,
  },
  spread: { justifyContent: 'space-between' },
  hearts: { flexDirection: 'row', alignItems: 'center', gap: 5 },
  prestige: { flexDirection: 'row', alignItems: 'center', gap: 3 },
  prestigeGap: { marginRight: 4 },
});
