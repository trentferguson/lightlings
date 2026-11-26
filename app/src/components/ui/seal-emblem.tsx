// A seal's crest: a pixel shield (flat top, round foot) in the seal's color with its
// 15x15 art inside, drawn in square cells like PixelHeart and PixelStar so it matches
// the sprites. The art comes from the API (content/triumphs/icons.yaml). Unfinished
// seals are dimmed.
import { useMemo } from 'react';
import Svg, { Path } from 'react-native-svg';

import { Colors } from '@/constants/theme';

const W = 25;
const H = 30;
const ART = 15;
const ART_X = 5;
const ART_Y = 6;
const DIM = 0.55;

type Cell = [number, number];

// The shield's distance inward from its outline at a pixel's center; the rim, gap, inner
// line and field are bands of it. Fixed, so it's worked out once.
const FRAME = (() => {
  const r = W / 2;
  const footY = H - r;
  const rim: Cell[] = [];
  const line: Cell[] = [];
  const field: Cell[] = [];
  for (let y = 0; y < H; y++) {
    for (let x = 0; x < W; x++) {
      const px = x + 0.5;
      const py = y + 0.5;
      let d = Math.min(px, W - px, py);
      if (py > footY) d = Math.min(d, r - Math.hypot(px - r, py - footY));
      if (d < 0) continue;
      if (d < 2) {
        rim.push([x, y]);
        continue;
      }
      field.push([x, y]);
      if (d >= 3 && d < 4) line.push([x, y]);
    }
  }
  return { rim: toPath(rim), line: toPath(line), field: toPath(field) };
})();

function toPath(cells: Cell[]) {
  return cells.map(([x, y]) => `M${x} ${y}h1v1h-1z`).join('');
}

function artPaths(art: string[] | undefined, dx = 0, dy = 0) {
  const full: Cell[] = [];
  const dim: Cell[] = [];
  (art ?? []).slice(0, ART).forEach((row, y) =>
    [...row.slice(0, ART)].forEach((c, x) => {
      if (c === 'X') full.push([dx + x, dy + y]);
      else if (c === 'x') dim.push([dx + x, dy + y]);
    }),
  );
  return { full: toPath(full), dim: toPath(dim) };
}

type Props = {
  art: string[];
  color: string;
  // The crest's height; it's a little narrower than tall
  size?: number;
  dim?: boolean;
};

export function SealEmblem({ art, color, size = 52, dim = false }: Props) {
  const paths = useMemo(() => artPaths(art, ART_X, ART_Y), [art]);
  return (
    <Svg width={(size * W) / H} height={size} viewBox={`0 0 ${W} ${H}`} opacity={dim ? 0.4 : 1}>
      <Path d={FRAME.field} fill={Colors.background} />
      <Path d={FRAME.field} fill={color} fillOpacity={0.08} />
      <Path d={FRAME.rim} fill={color} />
      <Path d={FRAME.line} fill={color} fillOpacity={DIM} />
      {paths.dim ? <Path d={paths.dim} fill={color} fillOpacity={DIM} /> : null}
      {paths.full ? <Path d={paths.full} fill={color} /> : null}
    </Svg>
  );
}

// The art alone, for small spots like the title under your name
export function SealGlyph({ art, color, scale = 1 }: { art: string[]; color: string; scale?: number }) {
  const paths = useMemo(() => artPaths(art), [art]);
  return (
    <Svg width={ART * scale} height={ART * scale} viewBox={`0 0 ${ART} ${ART}`}>
      {paths.dim ? <Path d={paths.dim} fill={color} fillOpacity={DIM} /> : null}
      {paths.full ? <Path d={paths.full} fill={color} /> : null}
    </Svg>
  );
}
