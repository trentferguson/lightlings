// A still of a companion cropped to its solid pixels, for small framed spots
// like the wish card's dialogue portrait. Unlike <Companion> it doesn't animate.
import { useMemo } from 'react';
import { PixelRatio, View } from 'react-native';

import { INDEX_CHARS, PixelSprite, TRANSPARENT } from '@/components/pixel-sprite';
import type { CompanionData, CompanionVariant } from '@/lib/api';

type Props = {
  companion: CompanionData;
  variant?: CompanionVariant;
  size: number;
  excited?: boolean;
  // For spots smaller than the sprite (a cropped one is ~45px): draw each sprite pixel as
  // this many *device* pixels instead of fitting `size`. Still crisp, and every companion
  // comes out at the same pixel density.
  devicePixels?: number;
};

export function CompanionPortrait({
  companion,
  variant,
  size,
  excited = false,
  devicePixels,
}: Props) {
  const sprite = useMemo(() => {
    const find = (name: string) => companion.frames.find((f) => f.name === name);
    const frame =
      (excited && (find('happy') ?? find('hop'))) || find('idle') || companion.frames[0];
    if (!frame) return null;

    // Crop to the opaque pixels: drops the empty margin and the translucent
    // ground shadow, so the companion fills the frame
    let top = Infinity;
    let left = Infinity;
    let bottom = -1;
    let right = -1;
    frame.rows.forEach((row, y) => {
      for (let x = 0; x < row.length; x++) {
        if (row[x] === TRANSPARENT) continue;
        const color = companion.palette[INDEX_CHARS.indexOf(row[x])];
        if (!color?.toUpperCase().endsWith('FF')) continue;
        top = Math.min(top, y);
        bottom = Math.max(bottom, y);
        left = Math.min(left, x);
        right = Math.max(right, x);
      }
    });
    if (bottom < 0) return null;

    const width = right - left + 1;
    const height = bottom - top + 1;
    return {
      rows: frame.rows.slice(top, bottom + 1).map((r) => r.slice(left, right + 1)),
      width,
      height,
      scale: devicePixels
        ? devicePixels / PixelRatio.get()
        : Math.max(1, Math.floor(size / Math.max(width, height))),
      palette: companion.palette.map((c) => variant?.colors[c] ?? c),
    };
  }, [companion, variant, size, excited, devicePixels]);

  if (!sprite) return null;
  return (
    <View accessibilityLabel={companion.name} accessible>
      <PixelSprite {...sprite} />
    </View>
  );
}
