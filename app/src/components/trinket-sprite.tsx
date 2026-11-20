// A trinket's pixel sprite (content/trinkets/*.png, encoded by the backend the
// same way companion frames are). `silhouette` paints it one flat dark color -
// how unfound trinkets show on the Collections shelf.
import { useMemo } from 'react';

import { PixelSprite } from '@/components/pixel-sprite';
import type { Trinket } from '@/lib/api';

const SILHOUETTE = '#2A2E46FF';

type Props = {
  trinket: Pick<Trinket, 'width' | 'height' | 'palette' | 'rows'>;
  scale?: number;
  silhouette?: boolean;
};

export function TrinketSprite({ trinket, scale = 3, silhouette = false }: Props) {
  const palette = useMemo(
    () => (silhouette ? trinket.palette.map(() => SILHOUETTE) : trinket.palette),
    [trinket.palette, silhouette],
  );
  return (
    <PixelSprite
      rows={trinket.rows}
      palette={palette}
      width={trinket.width}
      height={trinket.height}
      scale={scale}
    />
  );
}
