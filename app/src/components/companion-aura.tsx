// One layer of an aura (lib/auras.ts): its pixels drawn over a box AURA_PAD bigger than
// the sprite on every side, so it can reach past the companion's edges. One path per
// color, like PixelSprite.
import { memo, useMemo } from 'react';
import { StyleSheet } from 'react-native';
import Svg, { Path } from 'react-native-svg';

import { splitAlpha } from '@/components/pixel-sprite';
import { AURA_PAD, type AuraPixel } from '@/lib/auras';

type Props = { pixels: AuraPixel[]; width: number; height: number; scale: number };

export const AuraLayer = memo(function AuraLayer({ pixels, width, height, scale }: Props) {
  const paths = useMemo(() => {
    const byColor = new Map<string, string[]>();
    for (const p of pixels) {
      const parts = byColor.get(p.color) ?? [];
      const w = p.w ?? 1;
      parts.push(`M${p.x + AURA_PAD} ${p.y + AURA_PAD}h${w}v${p.h ?? 1}h${-w}z`);
      byColor.set(p.color, parts);
    }
    return [...byColor].map(([color, parts]) => ({ ...splitAlpha(color), key: color, d: parts.join('') }));
  }, [pixels]);
  if (!paths.length) return null;
  const w = width + AURA_PAD * 2;
  const h = height + AURA_PAD * 2;
  return (
    <Svg
      pointerEvents="none"
      width={w * scale}
      height={h * scale}
      viewBox={`0 0 ${w} ${h}`}
      style={[styles.layer, { left: -AURA_PAD * scale, top: -AURA_PAD * scale }]}>
      {paths.map((p) => (
        <Path key={p.key} d={p.d} fill={p.color} fillOpacity={p.opacity} />
      ))}
    </Svg>
  );
});

const styles = StyleSheet.create({ layer: { position: 'absolute' } });
