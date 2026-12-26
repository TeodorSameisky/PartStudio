/** Things by their name, with the link to their page. */
import { Link } from "@tanstack/react-router";
import { FileText } from "lucide-react";
import type { ReactNode } from "react";
import type { BomPlace, MpnInfo, MpnRef, NamedRef, PcbRevisionRef, ProductRef } from "@/api";
import { lifecycles, states } from "@/labels";
import { ExternalIcon } from "@/ui/Button";
import { classes } from "@/ui/classes";
import styles from "./Names.module.css";

export function Sub({ children }: { children: ReactNode }) {
  return <span className={styles.sub}>{children}</span>;
}

/** The number of a part. Numbers on a BOM can be unknown, then there is no page for them. */
export function PartLink({ kpn, known = true }: { kpn: string; known?: boolean }) {
  if (!known) return <span className={styles.kpn}>{kpn || "No number"}</span>;
  return (
    <Link to="/parts/$kpn" params={{ kpn }} className={styles.kpn}>
      {kpn}
    </Link>
  );
}

export function MpnLink({ mpn }: { mpn: MpnRef }) {
  return (
    <Link to="/mpns/$id" params={{ id: mpn.id }}>
      {mpn.mpn}
    </Link>
  );
}

export function Datasheet({ mpn }: { mpn: MpnInfo }) {
  if (!mpn.datasheet_url) return null;
  return (
    <ExternalIcon
      icon={FileText}
      href={mpn.datasheet_url}
      target="_blank"
      rel="noreferrer"
      label={`Datasheet of ${mpn.mpn}`}
      hint="Datasheet"
    />
  );
}

/** An MPN with its datasheet and what is special about it. */
export function MpnName({ mpn, restriction }: { mpn: MpnInfo; restriction?: string }) {
  return (
    <>
      <span className={styles.name}>
        <MpnLink mpn={mpn} />
        <Datasheet mpn={mpn} />
      </span>
      {mpn.custom_made && <Sub>Made to our specification</Sub>}
      {restriction && <Sub>{restriction}</Sub>}
    </>
  );
}

export function PcbLink({ pcb }: { pcb: NamedRef }) {
  return (
    <Link to="/pcbs/$id" params={{ id: pcb.id }}>
      {pcb.name}
    </Link>
  );
}

export function RevisionLink({
  revision,
  prefix = "",
}: {
  revision: PcbRevisionRef;
  prefix?: string;
}) {
  return (
    <>
      <Link to="/pcb-revisions/$id" params={{ id: revision.id }}>
        {prefix}
        {revision.name}
      </Link>
      {revision.state !== "approved" && ` (${states[revision.state].toLowerCase()})`}
    </>
  );
}

/**
 * The part of a BOM line. A line without a known part number says where it is on the board,
 * because nothing else tells what it stands for.
 */
export function BomPart({
  line,
}: {
  line: { kpn: string; known: boolean; description: string; places: readonly BomPlace[] };
}) {
  return (
    <>
      <PartLink kpn={line.kpn} known={line.known} />
      <Sub>{line.description}</Sub>
      {!line.known &&
        line.places.map(({ pcb, revision, references }) => (
          <Sub key={`${revision.id} ${references}`}>
            {pcb} {revision.name}
            {references && `: ${references}`}
          </Sub>
        ))}
    </>
  );
}

/** Tells the lines of a BOM apart, also those without a number. */
export function lineKey(line: { kpn: string; places: readonly BomPlace[] }): string {
  return line.kpn || line.places.map((one) => `${one.revision.id} ${one.references}`).join();
}

/** Whether somebody still makes the product matters wherever it is named. */
export function ProductLink({ product }: { product: ProductRef }) {
  return (
    <>
      <Link to="/products/$id" params={{ id: product.id }}>
        {product.name}
      </Link>
      {product.lifecycle !== "active" && ` (${lifecycles[product.lifecycle].toLowerCase()})`}
    </>
  );
}

/** Several things in one cell, separated by commas. */
export function Several<Item>({
  items,
  itemKey,
  none = "",
  children,
}: {
  items: readonly Item[];
  itemKey: (item: Item) => string;
  none?: ReactNode;
  children: (item: Item) => ReactNode;
}) {
  if (items.length === 0) return none;
  return items.map((item, index) => (
    <span key={itemKey(item)}>
      {index > 0 && ", "}
      {children(item)}
    </span>
  ));
}

/** A small picture beside a name in a list. */
export function Pictured({
  source,
  whole = false,
  children,
}: {
  source: string | null;
  /** A drawing must not be cut off. A photo may be, so that all have the same shape. */
  whole?: boolean;
  children: ReactNode;
}) {
  return (
    <span className={styles.pictured}>
      {source ? (
        <img
          src={source}
          alt=""
          loading="lazy"
          className={classes(styles.picture, whole && styles.whole)}
        />
      ) : (
        <span className={styles.picture} aria-hidden />
      )}
      <span>{children}</span>
    </span>
  );
}
