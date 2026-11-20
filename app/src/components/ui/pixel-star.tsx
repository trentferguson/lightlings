// A four-point pixel twinkle - the "wish upon a star" mark for companion wishes.
// Drawn as square cells like PixelHeart, so it matches the sprites.
import Svg, { Rect } from 'react-native-svg';

import { Colors } from '@/constants/theme';

const SHAPE = [
  '...X...',
  '...X...',
  '..XXX..',
  'XXXXXXX',
  '..XXX..',
  '...X...',
  '...X...',
];
const W = SHAPE[0].length;
const H = SHAPE.length;

export function PixelStar({
  scale = 2,
  color = Colors.void,
  glint = true,
}: {
  scale?: number;
  color?: string;
  glint?: boolean;
}) {
  return (
    <Svg width={W * scale} height={H * scale}>
      {SHAPE.flatMap((row, y) =>
        [...row].map((cell, x) =>
          cell === 'X' ? (
            <Rect
              key={`${x}-${y}`}
              x={x * scale}
              y={y * scale}
              width={scale}
              height={scale}
              fill={glint && x === 3 && y === 3 ? '#FFFFFF' : color}
            />
          ) : null,
        ),
      )}
    </Svg>
  );
}
