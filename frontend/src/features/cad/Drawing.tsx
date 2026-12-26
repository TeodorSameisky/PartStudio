/**
 * Drawings of symbols and footprints. What somebody points at in one of them is marked in all that
 * belong together, for example a pin and its pad.
 */
import { useQueries } from "@tanstack/react-query";
import {
  createContext,
  type KeyboardEvent,
  type MouseEvent,
  type ReactNode,
  type RefObject,
  useContext,
  useId,
  useMemo,
  useRef,
  useState,
} from "react";
import type { ItemVersionInfo, Spot, Spots } from "@/api";
import { listed } from "@/format";
import { itemKinds } from "@/labels";
import { Dialog } from "@/ui/Dialog";
import { Muted } from "@/ui/Feedback";
import styles from "./Cad.module.css";
import { PinText, plain } from "./PinText";
import { cadQueries } from "./queries";
import {
  captionOf,
  closest,
  isMarked,
  type Mark,
  numbersIn,
  type Pads,
  placeIn,
  sameNumbers,
} from "./spots";

const REACH = 12; // pixels between the pointer and a pin
const PAUSE = 1_000; // ms, then typing begins a new word
const BOLDER = 1.75; // times the width of a line

/** The ID of a drawing is part of its address, so browsers can keep each of them. */
export function drawingOf(version: { id: string; drawing: string }): string {
  return `/api/v1/cad-versions/${version.id}/drawing?v=${version.drawing}`;
}

// --- Drawings that belong together -------------------------------------------

interface Shown {
  item: ItemVersionInfo;
  spots: Spots | undefined; // as long as nobody has come close
}

interface Group {
  drawings: Shown[];
  pads: Pads;
  mark: Mark | undefined;
  point: (mark: Mark | undefined) => void;
  /** Somebody comes close, so the places of the pins are needed. */
  wake: () => void;
}

const GroupContext = createContext<Group | undefined>(undefined);
const SAME: Pads = {};

/** A symbol and its footprint, or a version and the one before it. */
export function DrawingGroup({
  items,
  pads = SAME,
  children,
}: {
  items: readonly (ItemVersionInfo | null)[];
  pads?: Pads;
  children: ReactNode;
}) {
  const [awake, setAwake] = useState(false);
  const [mark, point] = useMark();
  const known = items.filter((item) => item !== null);
  const found = useQueries({
    queries: known.map((item) => ({ ...cadQueries.spots(item), enabled: awake })),
  });
  const drawings = known.map((item, index) => ({ item, spots: found[index]?.data }));
  return (
    <GroupContext value={{ drawings, pads, mark, point, wake: () => setAwake(true) }}>
      {children}
    </GroupContext>
  );
}

/** The pointer moves far more often than it reaches another pin. */
function useMark(first?: Mark) {
  const [mark, setMark] = useState(first);
  const change = (next: Mark | undefined) =>
    setMark((last) => {
      const same =
        next?.kind === last?.kind && sameNumbers(next?.numbers ?? [], last?.numbers ?? []);
      return same ? last : next;
    });
  return [mark, change] as const;
}

function useGroup(): Group {
  const group = useContext(GroupContext);
  if (!group) throw new Error("A drawing has to stand in a group.");
  return group;
}

/** For a text about some pins or pads: they light up as long as somebody is at the text. */
export function useMarker({ kind }: ItemVersionInfo) {
  const { point, wake } = useGroup();
  const leave = () => point(undefined);
  return (numbers: readonly string[]) => {
    if (numbers.length === 0) return {};
    const enter = () => {
      wake();
      point({ kind, numbers });
    };
    return { onMouseEnter: enter, onMouseLeave: leave, onFocus: enter, onBlur: leave };
  };
}

/** What is marked in a small drawing. It stands beside its title, so that nothing moves. */
export function Caption({ item }: { item: ItemVersionInfo }) {
  const { drawings, mark, pads } = useGroup();
  const spots = drawings.find((one) => one.item.id === item.id)?.spots;
  if (!mark || !spots) return null;
  return (
    <span className={styles.marked} aria-hidden="true">
      <PinText>{captionOf(item, spots, numbersIn(item.kind, mark, pads))}</PinText>
    </span>
  );
}

/** The pin or pad below the pointer. */
function pointed(
  { clientX, clientY }: MouseEvent,
  picture: RefObject<Element | null>,
  { item, spots }: Shown,
): Mark | undefined {
  if (!picture.current || !spots) return undefined;
  const frame = picture.current.getBoundingClientRect();
  const place = placeIn(spots.view, frame, { x: clientX, y: clientY });
  const spot = closest(spots.spots, place, REACH / place.pixels);
  return spot && { kind: item.kind, numbers: spot.numbers };
}

// --- A small one on a page ---------------------------------------------------

/** It opens in a large window, together with those that belong to it. */
export function Drawing({
  item,
  lazy = false,
}: {
  item: ItemVersionInfo;
  /** Far down in a long list, so it can wait. */
  lazy?: boolean;
}) {
  const { drawings, pads, mark, point, wake } = useGroup();
  const picture = useRef<HTMLImageElement>(null);
  const large = useRef<HTMLDivElement>(null);
  const [first, setFirst] = useState<Mark>();
  const shown = drawings.find((one) => one.item.id === item.id) ?? { item, spots: undefined };
  const { spots } = shown;
  const numbers = mark && numbersIn(item.kind, mark, pads);
  return (
    <Dialog
      size="large"
      focus={large}
      title={listed([...new Set(drawings.map((one) => one.item.name))])}
      trigger={
        <button
          type="button"
          className={styles.frame}
          onPointerEnter={wake}
          onFocus={wake}
          onPointerMove={(event) => point(pointed(event, picture, shown))}
          onPointerLeave={() => point(undefined)}
          // With the keyboard there is no place at which somebody clicks.
          onClick={(event) => setFirst(event.detail ? pointed(event, picture, shown) : undefined)}
        >
          <img
            ref={picture}
            src={drawingOf(item)}
            alt={`Drawing of ${item.name}, enlarge`}
            loading={lazy ? "lazy" : undefined}
          />
          {spots && numbers && (
            <svg className={styles.spots} viewBox={viewBox(spots)} aria-hidden="true">
              {spots.spots
                .filter((spot) => isMarked(spot, numbers))
                .map((spot) => (
                  <Lit key={spot.numbers.join()} spot={spot} />
                ))}
            </svg>
          )}
        </button>
      }
    >
      <LargeDrawings drawings={drawings} pads={pads} opened={item} list={large} first={first} />
    </Dialog>
  );
}

const viewBox = ({ view }: Spots) => [view.x, view.y, view.width, view.height].join(" ");

/** The pin or pad itself in another colour, drawn once more above the drawing. */
function Lit({ spot }: { spot: Spot }) {
  return spot.places.map(({ area, x, y, lines, texts }) => (
    <g key={`${area.x} ${area.y}`} className={styles.lit} transform={`translate(${x} ${y})`}>
      {lines.map(({ path, width }) => (
        <path
          key={path}
          d={path}
          className={width ? undefined : styles.filled}
          strokeWidth={width ? width * BOLDER : undefined}
        />
      ))}
      {texts.map(({ text, x, y, size, angle, anchor }) => (
        <text
          key={`${x} ${y}`}
          {...{ x, y }}
          dy=".35em"
          fontSize={size}
          textAnchor={anchor}
          transform={`rotate(${angle} ${x} ${y})`}
        >
          <PinText as="tspan">{text}</PinText>
        </text>
      ))}
    </g>
  ));
}

// --- The large window --------------------------------------------------------

function LargeDrawings({
  drawings,
  pads,
  opened,
  list,
  first,
}: {
  drawings: Shown[];
  pads: Pads;
  opened: ItemVersionInfo;
  /** The pins of the one that was opened. */
  list: RefObject<HTMLDivElement | null>;
  /** What somebody clicked at in the small drawing. */
  first: Mark | undefined;
}) {
  const [kept, keep] = useMark(first);
  const [near, point] = useMark();
  const mark = near ?? kept;
  const versions = drawings.every(({ item }) => item.item === opened.item);
  return (
    <div className={styles.sheets}>
      {drawings.map((shown) => (
        <figure key={shown.item.id} className={styles.sheet}>
          <Sheet
            shown={shown}
            numbers={mark ? numbersIn(shown.item.kind, mark, pads) : []}
            point={point}
            keep={keep}
            {...(shown.item.id === opened.id && { list })}
          />
          <figcaption>
            {drawings.length > 1 && (
              <span className={styles.title}>
                {versions ? `Version ${shown.item.number}` : itemKinds[shown.item.kind]}
              </span>
            )}
            <span>
              {mark && shown.spots ? (
                <PinText>
                  {captionOf(shown.item, shown.spots, numbersIn(shown.item.kind, mark, pads))}
                </PinText>
              ) : (
                <Muted>Point at a {shown.item.symbol ? "pin" : "pad"} or use the arrow keys</Muted>
              )}
            </span>
          </figcaption>
        </figure>
      ))}
    </div>
  );
}

/** One drawing, and above it a list of its pins that nobody sees, but that the keyboard reaches. */
function Sheet({
  shown,
  numbers,
  point,
  keep,
  list,
}: {
  shown: Shown;
  numbers: readonly string[];
  point: (mark: Mark | undefined) => void;
  keep: (mark: Mark | undefined) => void;
  list?: RefObject<HTMLDivElement | null>;
}) {
  const { item, spots } = shown;
  const id = useId();
  const picture = useRef<HTMLImageElement>(null);
  const typed = useRef({ word: "", at: 0 });
  const all = spots?.spots ?? [];
  const exact = all.findIndex((spot) => sameNumbers(spot.numbers, numbers));
  const active = exact < 0 ? all.findIndex((spot) => isMarked(spot, numbers)) : exact;
  const names = useMemo(
    () => (spots ? spots.spots.map((one) => plain(captionOf(item, spots, one.numbers))) : []),
    [item, spots],
  );

  function press(event: KeyboardEvent) {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const next = target(event);
    const spot = all[next];
    if (!spot || next === active) return;
    event.preventDefault();
    point(undefined);
    keep({ kind: item.kind, numbers: spot.numbers });
  }

  function target({ key, timeStamp }: KeyboardEvent): number {
    if (key === "ArrowRight" || key === "ArrowDown") return Math.min(active + 1, all.length - 1);
    if (key === "ArrowLeft" || key === "ArrowUp") return Math.max(active - 1, 0);
    if (key === "Home") return 0;
    if (key === "End") return all.length - 1;
    if (key.length > 1) return -1;
    // The number or the name of a pin.
    const { word, at } = typed.current;
    const text = (timeStamp - at < PAUSE ? word : "") + key.toLowerCase();
    typed.current = { word: text, at: timeStamp };
    return names.findIndex((name) =>
      name
        .toLowerCase()
        .split(" ")
        .some((part) => part.startsWith(text)),
    );
  }

  return (
    <div className={styles.picture}>
      <img ref={picture} src={drawingOf(item)} alt={`Drawing of ${item.name}`} />
      <div
        ref={list}
        role="listbox"
        tabIndex={0}
        aria-label={`${item.symbol ? "Pins" : "Pads"} of ${item.name}`}
        aria-busy={!spots}
        aria-activedescendant={active < 0 ? undefined : `${id}-${active}`}
        onKeyDown={press}
        onPointerMove={(event) => point(pointed(event, picture, shown))}
        onPointerLeave={() => point(undefined)}
        onClick={(event) => keep(pointed(event, picture, shown))}
      >
        {spots && (
          <svg className={styles.spots} viewBox={viewBox(spots)} role="none">
            {all.map((spot, index) => (
              <g
                key={spot.numbers.join()}
                id={`${id}-${index}`}
                role="option"
                aria-label={names[index]}
                aria-selected={index === active}
              >
                {spot.places.map(({ area }) => (
                  <rect key={`${area.x} ${area.y}`} {...area} />
                ))}
                {isMarked(spot, numbers) && <Lit spot={spot} />}
              </g>
            ))}
          </svg>
        )}
      </div>
    </div>
  );
}
