import { View } from 'react-native';

import { Colors } from '@/constants/theme';

// The Ghost motif: a square turned 45deg with no rounding, so it stays crisp and pixel-ish
export function PixelDiamond({ size = 8, color = Colors.accent }: { size?: number; color?: string }) {
  return (
    <View
      style={{
        width: size,
        height: size,
        backgroundColor: color,
        transform: [{ rotate: '45deg' }],
      }}
    />
  );
}
