/** Symbols, footprints and 3D models as pictures with a few facts. */
import { Link } from "@tanstack/react-router";
import { Download, Maximize2 } from "lucide-react";
import type { ReactNode } from "react";
import type { CadContent, FootprintInfo, ItemVersionInfo } from "@/api";
import { count, formatLengths } from "@/format";
import { ExternalIcon, IconButton } from "@/ui/Button";
import { classes } from "@/ui/classes";
import { Dialog } from "@/ui/Dialog";
import { Muted } from "@/ui/Feedback";
import styles from "./Cad.module.css";
import { Caption, Drawing, DrawingGroup } from "./Drawing";
import { ModelView } from "./ModelView";

/** "pairs" stand beside each other, so that people can compare them. */
export function Tiles({ pairs = false, children }: { pairs?: boolean; children: ReactNode }) {
  return <div className={classes(styles.tiles, pairs && styles.pairs)}>{children}</div>;
}

/** Everything that a part has, always in the same places. */
export function ContentTiles({
  content: { symbol, footprint, pads },
  tools,
  about,
}: {
  content: CadContent;
  /** Icons beside the name. */
  tools?: ((item: ItemVersionInfo) => ReactNode) | undefined;
  /** What there is to say about it here. */
  about?: (item: ItemVersionInfo) => ReactNode;
}) {
  const drawing = (title: string, item: ItemVersionInfo | null) =>
    item ? (
      <DrawingTile title={title} item={item} tools={tools?.(item)}>
        {about?.(item)}
      </DrawingTile>
    ) : (
      <NoTile title={title} />
    );
  return (
    <DrawingGroup items={[symbol, footprint]} pads={pads}>
      <Tiles>
        {drawing("Symbol", symbol)}
        {drawing("Footprint", footprint)}
        {footprint?.footprint?.model ? <ModelTile item={footprint} /> : <NoTile title="3D model" />}
      </Tiles>
    </DrawingGroup>
  );
}

function Tile({
  title,
  caption,
  picture,
  children,
}: Record<"title" | "picture" | "children", ReactNode> & { caption?: ReactNode }) {
  return (
    <figure className={styles.tile}>
      {picture}
      <figcaption>
        <span className={styles.head}>
          <span className={styles.title}>{title}</span>
          {caption}
        </span>
        {children}
      </figcaption>
    </figure>
  );
}

function NoTile({ title }: { title: string }) {
  const nothing = (
    <div className={styles.frame}>
      <Muted>None</Muted>
    </div>
  );
  return (
    <Tile title={title} picture={nothing}>
      {null}
    </Tile>
  );
}

// --- Drawings ----------------------------------------------------------------

export function DrawingTile({
  title,
  item,
  tools,
  lazy,
  linked = true,
  children,
}: {
  title: string;
  item: ItemVersionInfo;
  tools?: ReactNode;
  lazy?: boolean;
  /** Its name leads to the library. */
  linked?: boolean;
  children?: ReactNode;
}) {
  return (
    <Tile
      title={title}
      caption={<Caption item={item} />}
      picture={<Drawing item={item} lazy={lazy ?? false} />}
    >
      <span className={styles.name}>
        {linked ? (
          <Link to="/library/$id" params={{ id: item.item }}>
            {item.name}
          </Link>
        ) : (
          item.name
        )}
        {tools}
      </span>
      <Muted>{describe(item)}</Muted>
      {children}
    </Tile>
  );
}

/** "8 pins" or "9 pads, SMD, 1.27 mm pitch, courtyard 6.2 × 5.4 mm". */
function describe({ symbol, footprint }: ItemVersionInfo): string {
  const facts = symbol
    ? [count(symbol.pins.length, "pin"), symbol.units > 1 && `${symbol.units} units`]
    : footprint
      ? [
          count(footprint.pads, "pad"),
          mountingOf(footprint),
          footprint.holes > 0 && count(footprint.holes, "hole"),
          footprint.pitch !== null && `${formatLengths([footprint.pitch])} pitch`,
          footprint.size && `courtyard ${formatLengths(footprint.size)}`,
        ]
      : [];
  return facts.filter(Boolean).join(", ");
}

export function mountingOf({ smd, through_hole }: FootprintInfo): string {
  if (smd > 0 && through_hole > 0) return "SMD and THT";
  return smd > 0 ? "SMD" : through_hole > 0 ? "THT" : "";
}

/** The file for KiCad. */
export function DownloadIcon({ item }: { item: ItemVersionInfo }) {
  return (
    <ExternalIcon
      icon={Download}
      href={`/api/v1/cad-versions/${item.id}/file`}
      download
      label={`Download ${item.name}`}
      hint="Download"
    />
  );
}

// --- 3D models ---------------------------------------------------------------

/** The 3D model of a footprint, on the pads of it. */
export function ModelTile({ title = "3D model", item }: { title?: string; item: ItemVersionInfo }) {
  const model = item.footprint?.model;
  return (
    <Tile title={title} picture={<Model item={item} />}>
      <span className={styles.name}>{model?.name}</span>
      {model?.size && <Muted>{formatLengths(model.size)}</Muted>}
    </Tile>
  );
}

/** The view itself, or why there is none. */
export function Model({ item }: { item: ItemVersionInfo }) {
  const model = item.footprint?.model;
  if (model?.state !== "ready") {
    return (
      <div className={styles.frame}>
        <Muted>
          {!model
            ? "No 3D model"
            : model.state === "waiting"
              ? "The 3D view is being made…"
              : model.problem}
        </Muted>
      </div>
    );
  }
  const source = `/api/v1/cad-versions/${item.id}/view?v=${model.view}`;
  return (
    <div className={styles.frame}>
      <ModelView source={source} name={item.name} />
      <Dialog
        size="large"
        title={item.name}
        trigger={
          <IconButton
            icon={Maximize2}
            label={`Enlarge the 3D view of ${item.name}`}
            hint="Enlarge"
            className={styles.enlarge}
          />
        }
      >
        <div className={styles.large}>
          <ModelView zoom source={source} name={item.name} />
        </div>
      </Dialog>
    </div>
  );
}
