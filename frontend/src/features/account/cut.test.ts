import { expect, test } from "vitest";
import { inside, MIDDLE, moved, placed, type Size } from "./cut";

const wide: Size = [400, 200];

test("a new cut is the largest square in the middle", () => {
  // The square of 200 pixels fills a stage of 100, so the picture is shown at half its size.
  expect(placed(MIDDLE, wide, 100)).toEqual({ width: 200, left: -50, top: 0 });
});

test("a cut never reaches over the edge", () => {
  expect(inside({ x: 0, y: 0, zoom: 1 }, wide)).toEqual({ x: 0.25, y: 0.5, zoom: 1 });
  expect(inside({ x: 1, y: 1, zoom: 2 }, wide)).toEqual({ x: 0.875, y: 0.75, zoom: 2 });
});

test("the picture follows the pointer", () => {
  // Moving it 25 pixels to the right shows what was 50 pixels further left in the picture.
  expect(moved(MIDDLE, wide, 100, 25, 0).x).toBeCloseTo(0.375);
  // Down is not possible, because the square is as high as the picture.
  expect(moved(MIDDLE, wide, 100, 0, 25).y).toBe(0.5);
});

test("zooming out moves the cut back into the picture", () => {
  const corner = inside({ x: 1, y: 0, zoom: 4 }, wide);
  expect(corner).toEqual({ x: 0.9375, y: 0.125, zoom: 4 });
  expect(inside({ ...corner, zoom: 1 }, wide)).toEqual({ x: 0.75, y: 0.5, zoom: 1 });
});
