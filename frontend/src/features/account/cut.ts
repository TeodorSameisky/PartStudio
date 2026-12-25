/**
 * The square part of a picture that becomes a portrait. The server cuts it out by the same
 * rules (platform/files/pictures.py): "x" and "y" say where its middle is, as a share of the
 * picture, and a zoom of 1 takes the largest square that fits.
 */
export interface Cut {
  x: number;
  y: number;
  zoom: number;
}

export type Size = readonly [width: number, height: number];

export const MIDDLE: Cut = { x: 0.5, y: 0.5, zoom: 1 };

function sideOf({ zoom }: Cut, [width, height]: Size): number {
  return Math.min(width, height) / zoom;
}

/** The nearest cut that does not reach over the edge of the picture. */
export function inside(cut: Cut, size: Size): Cut {
  const clamp = (middle: number, length: number) => {
    const half = sideOf(cut, size) / 2 / length;
    return Math.min(Math.max(middle, half), 1 - half);
  };
  return { ...cut, x: clamp(cut.x, size[0]), y: clamp(cut.y, size[1]) };
}

/** Where the whole picture lies when its cut fills a stage of this width, in pixels. */
export function placed(cut: Cut, size: Size, stage: number) {
  const side = sideOf(cut, size);
  const scale = stage / side;
  return {
    width: size[0] * scale,
    left: (side / 2 - cut.x * size[0]) * scale,
    top: (side / 2 - cut.y * size[1]) * scale,
  };
}

/** The cut after the picture was moved by some pixels of the stage. */
export function moved(cut: Cut, size: Size, stage: number, right: number, down: number): Cut {
  const scale = stage / sideOf(cut, size);
  return inside(
    { ...cut, x: cut.x - right / scale / size[0], y: cut.y - down / scale / size[1] },
    size,
  );
}
