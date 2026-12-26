/** Where the pins and pads are in a drawing, and which of them belong together. */
import type { Area, CadContent, ItemKind, ItemVersionInfo, Spot, Spots } from "@/api";
import { count } from "@/format";

/** The pads of those pins that have other numbers than their pads. */
export type Pads = CadContent["pads"];

/** What is marked: pins or pads, by their numbers. */
export interface Mark {
  kind: ItemKind;
  numbers: readonly string[];
}

/** The same pins or pads in a drawing of this kind. */
export function numbersIn(kind: ItemKind, mark: Mark, pads: Pads): readonly string[] {
  const { numbers } = mark;
  if (mark.kind === kind) return numbers;
  if (kind === "footprint") return numbers.flatMap((pin) => pads[pin] ?? [pin]);
  const others = Object.keys(pads).filter((pin) => pads[pin]?.some((pad) => numbers.includes(pad)));
  return [...numbers.filter((number) => !Object.hasOwn(pads, number)), ...others];
}

export function isMarked(spot: Spot, numbers: readonly string[]): boolean {
  return spot.numbers.some((number) => numbers.includes(number));
}

export function sameNumbers(one: readonly string[], other: readonly string[]): boolean {
  return one.length === other.length && one.every((number, index) => number === other[index]);
}

interface Place {
  x: number;
  y: number;
}

/** A place on the screen, in the units of the drawing. The drawing fills its frame in one way. */
export function placeIn(view: Area, frame: Area, at: Place) {
  const pixels = Math.min(frame.width / view.width, frame.height / view.height); // for each unit
  return {
    x: view.x + view.width / 2 + (at.x - frame.x - frame.width / 2) / pixels,
    y: view.y + view.height / 2 + (at.y - frame.y - frame.height / 2) / pixels,
    pixels,
  };
}

/** The closest pin or pad, if one is within reach. Of two at the same place it is the smaller. */
export function closest(spots: readonly Spot[], at: Place, reach: number): Spot | undefined {
  const near = spots.flatMap((spot) =>
    spot.places.flatMap(({ area: { x, y, width, height } }) => {
      const aside = Math.max(x - at.x, 0, at.x - x - width);
      const distance = Math.hypot(aside, Math.max(y - at.y, 0, at.y - y - height));
      return distance <= reach ? [{ spot, distance, size: width * height }] : [];
    }),
  );
  near.sort((one, other) => one.distance - other.distance || one.size - other.size);
  return near[0]?.spot;
}

const MOST = 6;

/** "1, 2, 3", or only the first of very many. */
function some(numbers: readonly string[]): string {
  const more = numbers.length - MOST;
  const shown = numbers.slice(0, MOST).join(", ");
  return more > 0 ? `${shown} and ${count(more, "more", "more")}` : shown;
}

/** What stands below a drawing: "3 VCC, power in" at a symbol, "3" at a footprint. */
export function captionOf(item: ItemVersionInfo, spots: Spots, numbers: readonly string[]): string {
  const drawn = spots.spots.filter((spot) => isMarked(spot, numbers));
  if (!item.symbol) {
    const pads = numbers.filter((number) => drawn.some((spot) => spot.numbers.includes(number)));
    return pads.length > 0 ? some(pads) : "No pad";
  }
  const pins = item.symbol.pins.filter((pin) => numbers.includes(pin.number));
  if (pins.length === 0) return "No pin";
  const all = <Key extends "number" | "name" | "type">(key: Key) => [
    ...new Set(pins.map((pin) => pin[key])),
  ];
  const names = all("name").filter((name) => name && name !== "~");
  return [
    [some(all("number")), names.join(" / ")].filter(Boolean).join(" "),
    ...all("type").map((type) => type.replaceAll("_", " ")),
    drawn.length === 0 && "hidden",
  ]
    .filter(Boolean)
    .join(", ");
}
