import { StyleSheet, View } from 'react-native';

import { Colors } from '@/constants/theme';

type Props = {
  checked: boolean;
  // Completed only because a harder goal implies it - shown half-tone
  implied?: boolean;
  color?: string;
};

// The Ghost diamond as a checkbox: an outline when open, filled when done,
// with a little highlight pixel so it reads as a gem rather than a flat square.
export function DiamondCheck({ checked, implied = false, color = Colors.accent }: Props) {
  if (!checked) return <View style={[styles.diamond, styles.open]} />;
  return (
    <View
      style={[
        styles.diamond,
        { backgroundColor: color, borderColor: color },
        implied && styles.implied,
      ]}>
      <View style={styles.shine} />
    </View>
  );
}

const SIZE = 13;

const styles = StyleSheet.create({
  diamond: {
    width: SIZE,
    height: SIZE,
    borderWidth: 2,
    transform: [{ rotate: '45deg' }],
  },
  open: { borderColor: Colors.textMuted },
  implied: { opacity: 0.45 },
  shine: {
    position: 'absolute',
    left: 1,
    top: 1,
    width: 3,
    height: 3,
    backgroundColor: 'rgba(255, 255, 255, 0.6)',
  },
});
