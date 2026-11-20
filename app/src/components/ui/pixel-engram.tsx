// A pixel engram: the faceted gem an expedition's loot arrives as, in its
// rarity's color, before it's decrypted into the trinket. Square cells like
// PixelHeart, so it matches the sprites.
import Svg, { Rect } from 'react-native-svg';

// X outline, L lit facet, M body, D shaded facet
const SHAPE = [
  '...XXX...',
  '..XLLLX..',
  '.XLLMMMX.',
  'XLLMMMDDX',
  'XLMMMMDDX',
  'XLMMMDDDX',
  '.XMMDDDX.',
  '..XDDDX..',
  '...XXX...',
];
const W = SHAPE[0].length;
const H = SHAPE.length;

function mix(hex: string, toward: string, amount: number): string {
  const channel = (c: string, i: number) => parseInt(c.slice(1 + i * 2, 3 + i * 2), 16);
  const out = [0, 1, 2].map((i) =>
    Math.round(channel(hex, i) + (channel(toward, i) - channel(hex, i)) * amount)
      .toString(16)
      .padStart(2, '0'),
  );
  return `#${out.join('')}`;
}

export function PixelEngram({ color, scale = 3 }: { color: string; scale?: number }) {
  const fills: Record<string, string> = {
    X: mix(color, '#0B0C16', 0.75),
    L: mix(color, '#FFFFFF', 0.55),
    M: color,
    D: mix(color, '#0B0C16', 0.3),
  };
  return (
    <Svg width={W * scale} height={H * scale}>
      {SHAPE.flatMap((row, y) =>
        [...row].map((cell, x) =>
          cell === '.' ? null : (
            <Rect
              key={`${x}-${y}`}
              x={x * scale}
              y={y * scale}
              width={scale}
              height={scale}
              fill={fills[cell]}
            />
          ),
        ),
      )}
    </Svg>
  );
}
