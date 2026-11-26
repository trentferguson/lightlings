import { memo, useMemo } from 'react';
import Svg, { Path } from 'react-native-svg';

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

type Layer = { key: string; d: string; color: string; opacity: number };

// "#RRGGBBAA" -> fill + opacity (react-native-svg is reliable with 6-digit hex)
function splitAlpha(color: string): { color: string; opacity: number } {
  return { color: color.slice(0, 7), opacity: parseInt(color.slice(7, 9) || 'FF', 16) / 255 };
}

// One path per palette color, made of its horizontal runs. Every native SVG element is a
// view, so a 64x64 frame drawn as one rect per run was ~600 views; this is ~12.
function toLayers(rows: string[], palette: string[]): Layer[] {
  const paths = new Map<string, string[]>();
  rows.forEach((row, y) => {
    let x = 0;
    while (x < row.length) {
      const ch = row[x];
      let length = 1;
      while (x + length < row.length && row[x + length] === ch) length++;
      if (ch !== TRANSPARENT) {
        const parts = paths.get(ch) ?? [];
        parts.push(`M${x} ${y}h${length}v1h${-length}z`);
        paths.set(ch, parts);
      }
      x += length;
    }
  });
  return [...paths].map(([ch, parts]) => ({
    key: ch,
    d: parts.join(''),
    ...splitAlpha(palette[INDEX_CHARS.indexOf(ch)]),
  }));
}

export const PixelSprite = memo(function PixelSprite({ rows, palette, width, height, scale }: Props) {
  const layers = useMemo(() => toLayers(rows, palette), [rows, palette]);
  return (
    // react-native-svg has no shapeRendering="crispEdges"; a whole-number scale
    // keeps every run's edge on a device pixel, so there are no blurry seams anyway
    <Svg width={width * scale} height={height * scale} viewBox={`0 0 ${width} ${height}`}>
      {layers.map((l) => (
        <Path key={l.key} d={l.d} fill={l.color} fillOpacity={l.opacity} />
      ))}
    </Svg>
  );
});
