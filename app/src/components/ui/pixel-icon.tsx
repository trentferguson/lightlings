// Small pixel-art glyphs drawn from text grids ("X" = filled), like PixelHeart and
// PixelStar, so icons match the sprites instead of looking like system symbols.
import Svg, { Rect } from 'react-native-svg';

import { Colors } from '@/constants/theme';

export const PIXEL_ICONS = {
  lost_sector: [
    '...XXX...',
    '.XX...XX.',
    '.X.....X.',
    'X..XXX..X',
    'X.X...X.X',
    'X.X.X.X.X',
    'X.X.X.X.X',
    'X.X...X.X',
    '.........',
  ],
  mission: [
    '.XXXXXXX.',
    '.X.....X.',
    '.X..X..X.',
    '.X.X.X.X.',
    '.X.....X.',
    '.X.X.X.X.',
    '.X..X..X.',
    '..X...X..',
    '...XXX...',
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
    'XXXXXXXXX',
    '.X.X.X.X.',
    '.XXXXXXX.',
    '.X.X.X.X.',
    '.XXXXXXX.',
    '.X.X.X.X.',
    '.X.X.X.X.',
    '...X.X...',
    '.........',
  ],
  raid: [
    'X.......X',
    '.X.XXX.X.',
    '..X...X..',
    '.X..X..X.',
    '.X.XXX.X.',
    '.X..X..X.',
    '..X...X..',
    '.X.XXX.X.',
    'X.......X',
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
  // Signature-trait icons (TRAIT_ICONS in core/traits.py)
  shield: [
    'XXXXXXXXX',
    'X.......X',
    'X..XXX..X',
    'X..XXX..X',
    'X.......X',
    '.X.....X.',
    '..X...X..',
    '...X.X...',
    '....X....',
  ],
  skull: [
    '..XXXXX..',
    '.XXXXXXX.',
    'XXXXXXXXX',
    'X..XXX..X',
    'X..XXX..X',
    'XXXX.XXXX',
    '.XXXXXXX.',
    '..X.X.X..',
    '..XXXXX..',
  ],
  bolt: [
    '.....XXX.',
    '....XXX..',
    '...XXX...',
    '..XXXXXX.',
    '.XXXXXX..',
    '....XXX..',
    '...XXX...',
    '..XX.....',
    '.X.......',
  ],
  flame: [
    '....X....',
    '...XX....',
    '...XXX...',
    '..XXXX.X.',
    '.XXX.XXX.',
    '.XX...XX.',
    'XX..X..XX',
    'XX.XXX.XX',
    '.XXXXXXX.',
  ],
  bone: ['XX.....XX', 'XXX...XXX', '.XXXXXXX.', 'XXX...XXX', 'XX.....XX'],
  paw: [
    '..X...X..',
    '.XXX.XXX.',
    '..X...X..',
    'X.......X',
    'XX.XXX.XX',
    '..XXXXX..',
    '.XXXXXXX.',
    '.XXXXXXX.',
    '..XX.XX..',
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
