// A chunky, game-style bar. With `segments` the fill is split into discrete blocks
// (XP / Bond meters); without, it's one solid fill with a highlight stripe on top,
// the way pixel-art health bars catch the light.
import { StyleSheet, View } from 'react-native';

import { Colors } from '@/constants/theme';

type Props = {
  value: number;
  height?: number;
  color?: string;
  segments?: number;
};

export function ProgressBar({ value, height = 10, color = Colors.accent, segments }: Props) {
  const clamped = Math.max(0, Math.min(value, 1));
  const radius = Math.min(3, height / 3);

  if (segments && segments > 1) {
    const filled = clamped * segments;
    return (
      <View style={[styles.segmentRow, { height }]}>
        {Array.from({ length: segments }, (_, i) => {
          const fill = Math.max(0, Math.min(filled - i, 1));
          return (
            <View key={i} style={[styles.segment, { borderRadius: radius }]}>
              {fill > 0 && (
                <View
                  style={[
                    styles.fill,
                    { width: `${fill * 100}%`, backgroundColor: color, borderRadius: radius },
                  ]}>
                  <View style={styles.shine} />
                </View>
              )}
            </View>
          );
        })}
      </View>
    );
  }

  return (
    <View style={[styles.track, { height, borderRadius: radius }]}>
      {clamped > 0 && (
        <View
          style={[
            styles.fill,
            { width: `${clamped * 100}%`, backgroundColor: color, borderRadius: radius },
          ]}>
          <View style={styles.shine} />
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  track: { overflow: 'hidden', backgroundColor: Colors.backgroundSelected },
  segmentRow: { flexDirection: 'row', gap: 3 },
  segment: { flex: 1, overflow: 'hidden', backgroundColor: Colors.backgroundSelected },
  fill: { height: '100%', overflow: 'hidden' },
  shine: {
    height: '35%',
    backgroundColor: 'rgba(255, 255, 255, 0.28)',
  },
});
