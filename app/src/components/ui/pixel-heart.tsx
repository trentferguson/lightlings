// A pixel-art heart drawn as square cells, so it matches the companion sprites.
// `fill` (0-1) fills it left to right - the next Bond heart fills up as you earn Bond.
import { View } from 'react-native';
import Svg, { Rect } from 'react-native-svg';

import { Colors } from '@/constants/theme';

const SHAPE = [
  '.XX.XX.',
  'XXXXXXX',
  'XXXXXXX',
  '.XXXXX.',
  '..XXX..',
  '...X...',
];
const SHINE: [number, number][] = [[1, 1]];

const W = SHAPE[0].length;
const H = SHAPE.length;

type Props = {
  fill: number;
  scale?: number;
  color?: string;
};

export function PixelHeart({ fill, scale = 3, color = Colors.bond }: Props) {
  const clamped = Math.max(0, Math.min(fill, 1));
  const width = W * scale;
  const height = H * scale;

  return (
    <View style={{ width, height }}>
      <HeartSvg color={Colors.backgroundSelected} scale={scale} />
      {clamped > 0 && (
        // Snap the clip to whole heart pixels so a half heart still looks pixelated
        <View
          style={{
            position: 'absolute',
            left: 0,
            top: 0,
            height,
            width: Math.max(1, Math.round(clamped * W)) * scale,
            overflow: 'hidden',
          }}>
          <HeartSvg color={color} scale={scale} shine={clamped === 1 || clamped * W >= 2} />
        </View>
      )}
    </View>
  );
}

function HeartSvg({ color, scale, shine = false }: { color: string; scale: number; shine?: boolean }) {
  return (
    // No shapeRendering in react-native-svg; whole-number scale keeps edges on device pixels
    <Svg width={W * scale} height={H * scale}>
      {SHAPE.flatMap((row, y) =>
        [...row].map((cell, x) =>
          cell === 'X' ? (
            <Rect key={`${x}-${y}`} x={x * scale} y={y * scale} width={scale} height={scale} fill={color} />
          ) : null,
        ),
      )}
      {shine &&
        SHINE.map(([x, y]) => (
          <Rect
            key={`s-${x}-${y}`}
            x={x * scale}
            y={y * scale}
            width={scale}
            height={scale}
            fill="#FFFFFF"
            fillOpacity={0.55}
          />
        ))}
    </Svg>
  );
}
