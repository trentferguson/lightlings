// Small pixel-art glyphs drawn from text grids ("X" = filled), like PixelHeart and
// PixelStar, so icons match the sprites instead of looking like system symbols.
import Svg, { Rect } from 'react-native-svg';

import { Colors } from '@/constants/theme';

export const PIXEL_ICONS = {
  lost_sector: [
    '...XXX...',
    '.XX...XX.',
    '.X.....X.',
    'X.......X',
    'X.......X',
    'X.......X',
    'X.......X',
    'X.......X',
    'XXXXXXXXX',
  ],
  mission: [
    'X........',
    'XXXXXX...',
    'XXXXXXXX.',
    'XXXXXX...',
    'X........',
    'X........',
    'X........',
    'X........',
    'XX.......',
  ],
  exotic_mission: [
    '....X....',
    '...XXX...',
    '..XXXXX..',
    '.XXX.XXX.',
    'XXX...XXX',
    '.XXX.XXX.',
    '..XXXXX..',
    '...XXX...',
    '....X....',
  ],
  dungeon: [
    'X.X.X.X.X',
    'XXXXXXXXX',
    'X.......X',
    'X.X.X.X.X',
    'X.X.X.X.X',
    'X.X.X.X.X',
    'X.X.X.X.X',
    'X.X.X.X.X',
    'XXXXXXXXX',
  ],
  // An arched gate, bigger than the dungeon's
  raid: [
    '..XXXXX..',
    '.X.....X.',
    'X..XXX..X',
    'X.X...X.X',
    'X.X...X.X',
    'X.X...X.X',
    'X.X...X.X',
    'X.X...X.X',
    'XXXX.XXXX',
  ],
  link: ['.XXX..XXX.', 'X...XX...X', 'X...XX...X', '.XXX..XXX.'],
  hourglass: ['XXXXX', 'X...X', '.X.X.', '..X..', '.XXX.', 'XXXXX', 'XXXXX'],
  odds: [
    '..XXX..',
    '.X...X.',
    'X..X..X',
    'X.XXX.X',
    'X..X..X',
    '.X...X.',
    '..XXX..',
  ],
} as const;

export type PixelIconName = keyof typeof PIXEL_ICONS;

// Whole-number scale keeps every cell on device pixels (react-native-svg has no
// shapeRendering)
export function PixelIcon({
  name,
  scale = 2,
  color = Colors.accent,
}: {
  name: PixelIconName;
  scale?: number;
  color?: string;
}) {
  const shape = PIXEL_ICONS[name];
  return (
    <Svg width={shape[0].length * scale} height={shape.length * scale}>
      {shape.flatMap((row, y) =>
        [...row].map((cell, x) =>
          cell === 'X' ? (
            <Rect key={`${x}-${y}`} x={x * scale} y={y * scale} width={scale} height={scale} fill={color} />
          ) : null,
        ),
      )}
    </Svg>
  );
}

export function isPixelIcon(name: string): name is PixelIconName {
  return name in PIXEL_ICONS;
}
