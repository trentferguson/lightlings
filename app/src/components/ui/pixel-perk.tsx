// A pixel five-point star with little rays - the mark for companion traits (extra Bond
// on what it loves). Five points + rays keeps it distinct from the wish twinkle
// (PixelStar, four points). Drawn as square cells like PixelHeart.
import Svg, { Rect } from 'react-native-svg';

import { Colors } from '@/constants/theme';

// X = star, o = ray (drawn softer, like a glow)
const SHAPE = [
  '.....o.....',
  '.o.......o.',
  '.....X.....',
  '....XXX....',
  'o.XXXXXXX.o',
  '...XXXXX...',
  '....XXX....',
  '...XX.XX...',
  '...X...X...',
  '...........',
  '.o...o...o.',
];
const W = SHAPE[0].length;
const H = SHAPE.length;

export function PixelPerk({ scale = 1, color = Colors.bond }: { scale?: number; color?: string }) {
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
              fill={color}
              opacity={cell === 'o' ? 0.6 : 1}
            />
          ),
        ),
      )}
    </Svg>
  );
}
