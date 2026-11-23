// The raid's odds as a bar: one colored piece per source, the numbers in a line under it. The
// server sends the pieces (they add up to the chance it rolls against), so nothing here
// redoes the formula. A cap trims the pieces to fit, since the bar is the chance.
import { StyleSheet, View } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { Colors, Spacing } from '@/constants/theme';
import type { ChancePart } from '@/lib/api';
import { wholePercents } from '@/lib/expeditions';

const PART_COLORS: Record<ChancePart['kind'], string> = {
  base: Colors.textMuted,
  fireteam: Colors.arc,
  specialty: Colors.accent,
  friends: Colors.bond,
  trinkets: Colors.accent,
  cap: Colors.textMuted,
  rewind: Colors.accent,
};
const PART_NAMES: Record<ChancePart['kind'], string> = {
  base: 'base',
  fireteam: 'fireteam',
  specialty: 'specialists',
  friends: 'friends',
  trinkets: 'trinkets',
  cap: 'cap',
  rewind: 'rewind',
};

export function OddsBar({
  parts,
  chance,
  trinketColor,
}: {
  parts: ChancePart[];
  chance: number;
  trinketColor: string;
}) {
  const color = (kind: ChancePart['kind']) =>
    kind === 'trinkets' || kind === 'rewind' ? trinketColor : PART_COLORS[kind];
  const gains = parts.filter((p) => p.amount > 0);
  const total = gains.reduce((sum, p) => sum + p.amount, 0);
  const scale = total > 0 ? Math.min(1, chance / total) : 0;
  const whole = wholePercents(
    parts.map((p) => p.amount),
    chance,
  );
  // A piece that rounds to nothing isn't worth a mention (the base always is)
  const shown = parts
    .map((part, i) => ({ part, value: whole[i] }))
    .filter(({ part, value }) => part.kind === 'base' || value !== 0);
  return (
    <View
      style={styles.block}
      accessible
      accessibilityLabel={`Odds: ${shown.map(({ part, value }) => `${value} percent ${PART_NAMES[part.kind]}`).join(', ')}`}>
      <View style={styles.bar}>
        {gains.map((p) => (
          <View
            key={p.kind}
            style={{
              width: `${p.amount * scale * 100}%`,
              backgroundColor: color(p.kind),
            }}
          />
        ))}
      </View>
      <View style={styles.legend}>
        {shown.map(({ part, value }) => (
          <ThemedText
            key={part.kind}
            type="small"
            themeColor="textSecondary"
            style={styles.legendItem}>
            <ThemedText type="smallBold" style={[styles.legendItem, { color: color(part.kind) }]}>
              {part.kind === 'base' ? '' : value > 0 ? '+' : '−'}
              {Math.abs(value)}
            </ThemedText>{' '}
            {PART_NAMES[part.kind]}
          </ThemedText>
        ))}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  block: { gap: 6 },
  bar: {
    flexDirection: 'row',
    height: 8,
    borderRadius: 4,
    overflow: 'hidden',
    backgroundColor: Colors.backgroundSelected,
  },
  legend: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    columnGap: Spacing.three - 4,
    rowGap: 2,
  },
  legendItem: { fontSize: 12, lineHeight: 16 },
});
