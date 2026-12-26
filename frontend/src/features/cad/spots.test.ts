import { expect, test } from "vitest";
import type { ItemVersionInfo, Pin, Spots } from "@/api";
import { captionOf, closest, numbersIn, placeIn } from "./spots";

const area = (x: number, y: number, width: number, height: number) => ({ x, y, width, height });

const spot = (numbers: string[], ...where: Parameters<typeof area>) => ({
  numbers,
  places: [{ area: area(...where), x: 0, y: 0, lines: [], texts: [] }],
});

const spots: Spots = {
  view: area(0, 0, 20, 10),
  spots: [
    spot(["1"], 0, 0, 2, 1),
    spot(["2", "3"], 0, 4, 2, 1),
    spot(["9"], 8, 2, 6, 6),
    spot(["10"], 10, 4, 1, 1),
  ],
};

test("a pin and its pad have the same number, unless the symbol says something else", () => {
  const pads = { A: ["1", "3"], K: ["2"], "1": ["7"] };
  expect(numbersIn("footprint", { kind: "symbol", numbers: ["A", "5"] }, pads)).toEqual([
    "1",
    "3",
    "5",
  ]);
  // There may be a pin 3 as well. If there is none, nothing is marked for it.
  expect(numbersIn("symbol", { kind: "footprint", numbers: ["3"] }, pads)).toEqual(["3", "A"]);
  expect(numbersIn("symbol", { kind: "footprint", numbers: ["1"] }, pads)).toEqual(["A"]);
  expect(numbersIn("symbol", { kind: "symbol", numbers: ["1"] }, pads)).toEqual(["1"]);
});

test("a place on the screen becomes a place in the drawing", () => {
  // The frame is higher than the drawing needs, so there is space above and below it.
  const frame = area(100, 50, 200, 200);
  expect(placeIn(spots.view, frame, { x: 100, y: 100 })).toEqual({ x: 0, y: 0, pixels: 10 });
  expect(placeIn(spots.view, frame, { x: 300, y: 200 })).toEqual({ x: 20, y: 10, pixels: 10 });
});

test("the closest pin or pad is found, and nothing far away", () => {
  const at = (x: number, y: number) => closest(spots.spots, { x, y }, 1)?.numbers;
  expect(at(1, 0.5)).toEqual(["1"]);
  expect(at(2.9, 0.5)).toEqual(["1"]);
  expect(at(5, 0.5)).toBeUndefined();
  expect(at(8.5, 2.5)).toEqual(["9"]);
  expect(at(10.5, 4.5)).toEqual(["10"]); // it lies above a larger pad
});

test("the text says what is marked", () => {
  const pin = (number: string, name: string, type = "passive"): Pin => ({
    number,
    name,
    type,
    unit: 1,
  });
  const symbol = {
    symbol: {
      reference: "U",
      units: 1,
      pins: [pin("1", "VCC", "power_in"), pin("2", "GND"), pin("3", "GND"), pin("4", "~")],
    },
  } as ItemVersionInfo;
  const footprint = { symbol: null } as ItemVersionInfo;
  expect(captionOf(symbol, spots, ["1"])).toBe("1 VCC, power in");
  expect(captionOf(symbol, spots, ["2", "3"])).toBe("2, 3 GND, passive");
  expect(captionOf(symbol, spots, ["4"])).toBe("4, passive, hidden");
  expect(captionOf(symbol, spots, ["9"])).toBe("No pin");
  expect(captionOf(footprint, spots, ["3", "9"])).toBe("3, 9");
  expect(captionOf(footprint, spots, ["11"])).toBe("No pad");
});
