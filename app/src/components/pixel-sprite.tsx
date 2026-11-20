import { memo, useMemo } from 'react';
import Svg, { Rect } from 'react-native-svg';

// Keep in sync with core/companions.py
export const INDEX_CHARS = '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ';
export const TRANSPARENT = '.';

type Props = {
  rows: string[];
  // "#RRGGBBAA" per palette index (variant colors already applied)
  palette: string[];
  width: number;
  height: number;
  scale: number;
};

type Run = { x: number; y: number; length: number; color: string; opacity: number };

// "#RRGGBBAA" -> fill + opacity (react-native-svg is reliable with 6-digit hex)
function splitAlpha(color: string): { color: string; opacity: number } {
  return { color: color.slice(0, 7), opacity: parseInt(color.slice(7, 9) || 'FF', 16) / 255 };
}

// Merge horizontal runs of the same color into one rect - a 32x32 frame drops
// from ~1000 rects to a few hundred
function toRuns(rows: string[], palette: string[]): Run[] {
  const runs: Run[] = [];
  rows.forEach((row, y) => {
    let x = 0;
    while (x < row.length) {
      const ch = row[x];
      let length = 1;
      while (x + length < row.length && row[x + length] === ch) length++;
      if (ch !== TRANSPARENT) {
        runs.push({ x, y, length, ...splitAlpha(palette[INDEX_CHARS.indexOf(ch)]) });
      }
      x += length;
    }
  });
  return runs;
}

export const PixelSprite = memo(function PixelSprite({ rows, palette, width, height, scale }: Props) {
  const runs = useMemo(() => toRuns(rows, palette), [rows, palette]);
  return (
    // react-native-svg has no shapeRendering="crispEdges"; a whole-number scale
    // keeps every rect edge on a device pixel, so there are no blurry seams anyway
    <Svg width={width * scale} height={height * scale} viewBox={`0 0 ${width} ${height}`}>
      {runs.map((r) => (
        <Rect
          key={`${r.x}-${r.y}`}
          x={r.x}
          y={r.y}
          width={r.length}
          height={1}
          fill={r.color}
          fillOpacity={r.opacity}
        />
      ))}
    </Svg>
  );
});
