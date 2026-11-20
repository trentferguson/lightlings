// A seal's emblem: a pixel diamond in the seal's color with its glyph inside, drawn in
// square cells like PixelHeart and PixelStar so it matches the sprites. Unfinished
// seals are dimmed.
import Svg, { Polygon, Rect } from 'react-native-svg';

import { Colors } from '@/constants/theme';
import type { SealIcon } from '@/lib/api';

// 7x7 glyphs ("X" = filled). Keep in sync with ICONS in core/triumphs.py.
export const SEAL_GLYPHS: Record<SealIcon, string[]> = {
  moon: ['..XXX..', '.XX....', 'XX.....', 'XX.....', 'XX.....', '.XX....', '..XXX..'],
  heart: ['.......', '.XX.XX.', 'XXXXXXX', 'XXXXXXX', '.XXXXX.', '..XXX..', '...X...'],
  flag: ['X......', 'XXXXX..', 'XXXXXXX', 'XXXXX..', 'X......', 'X......', 'XX.....'],
  gem: ['..XXX..', '.XXXXX.', 'XXXXXXX', 'XXXXXXX', '.XXXXX.', '..XXX..', '...X...'],
};

type Props = {
  icon: SealIcon;
  color: string;
  size?: number;
  dim?: boolean;
};

// Drawn on a 40-unit grid: the outer diamond, a dark inner diamond, then the
// glyph at 2 units per cell in the middle
export function SealEmblem({ icon, color, size = 52, dim = false }: Props) {
  const cells = SEAL_GLYPHS[icon] ?? SEAL_GLYPHS.gem;
  const origin = 20 - (cells[0].length * 2) / 2;
  return (
    <Svg width={size} height={size} viewBox="0 0 40 40" opacity={dim ? 0.4 : 1}>
      <Polygon points="20,1 39,20 20,39 1,20" fill={color} fillOpacity={0.18} />
      <Polygon points="20,4 36,20 20,36 4,20" fill="none" stroke={color} strokeWidth={2} />
      <Polygon points="20,9 31,20 20,31 9,20" fill={Colors.background} />
      {cells.flatMap((row, y) =>
        [...row].map((cell, x) =>
          cell === 'X' ? (
            <Rect
              key={`${x}-${y}`}
              x={origin + x * 2}
              y={origin + y * 2}
              width={2}
              height={2}
              fill={color}
            />
          ) : null,
        ),
      )}
    </Svg>
  );
}

export function SealGlyph({ icon, color, scale = 2 }: { icon: SealIcon; color: string; scale?: number }) {
  const cells = SEAL_GLYPHS[icon] ?? SEAL_GLYPHS.gem;
  return (
    <Svg width={cells[0].length * scale} height={cells.length * scale}>
      {cells.flatMap((row, y) =>
        [...row].map((cell, x) =>
          cell === 'X' ? (
            <Rect key={`${x}-${y}`} x={x * scale} y={y * scale} width={scale} height={scale} fill={color} />
          ) : null,
        ),
      )}
    </Svg>
  );
}
