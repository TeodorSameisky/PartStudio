import { Tooltip } from "@base-ui/react/tooltip";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { ChevronRight, Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { type ComponentDetail, type ComponentRow, whenSignedOut } from "@/api";
import { DrawingGroup } from "@/features/cad/Drawing";
import { DrawingTile } from "@/features/cad/Tiles";
import { Button, ExternalButton, IconButton } from "@/ui/Button";
import { ErrorText, Loaded, Muted } from "@/ui/Feedback";
import { FilterSelect, Filters, SearchField } from "@/ui/Field";
import { Fact, Facts } from "@/ui/Page";
import { Pager } from "@/ui/Pager";
import { isInKicad, place, signIn, wantsSignIn } from "./kicad";
import styles from "./Panel.module.css";
import { type PanelSearch, panelQueries } from "./queries";

/**
 * The approved parts, narrow enough for the side of KiCad's schematic editor. It has no links:
 * KiCad would open them in this place, and there is no way back.
 */
export function Panel() {
  const [signedOut, setSignedOut] = useState(false);
  useEffect(() => whenSignedOut(() => setSignedOut(true)), []);
  if (!isInKicad()) return <Elsewhere />;
  if (signedOut) return <SignIn />;
  return (
    <Tooltip.Provider delay={400}>
      <Parts />
    </Tooltip.Provider>
  );
}

/** Somebody has opened the address of the panel in a browser. */
function Elsewhere() {
  return (
    <main className={styles.message}>
      <h1>This page belongs in KiCad</h1>
      <p>There it shows the approved parts, which can be placed in the schematic.</p>
      <ExternalButton href="/account/kicad">How to set it up</ExternalButton>
    </main>
  );
}

function SignIn() {
  const { mutate, isPending, isSuccess, error } = useMutation({ mutationFn: signIn });
  useEffect(() => {
    if (wantsSignIn()) mutate();
  }, [mutate]);
  return (
    <main className={styles.message}>
      <h1>PartStudio</h1>
      <p role="status">
        {isSuccess
          ? "Go on in your browser. The parts appear here afterwards."
          : "Sign in to see the parts."}
      </p>
      <Button look={isSuccess ? "plain" : "main"} busy={isPending} onClick={() => mutate()}>
        {isSuccess ? "Open the browser again" : "Sign in"}
      </Button>
      <ErrorText error={error} />
    </main>
  );
}

function Parts() {
  const [search, setSearch] = useState<PanelSearch>({});
  const found = useQuery({ ...panelQueries.parts(search), placeholderData: keepPreviousData });
  const { data: categories = [] } = useQuery(panelQueries.categories());
  // Another filter starts at the first page.
  const change = (changes: PanelSearch) =>
    setSearch((before) => ({ ...before, page: undefined, ...changes }));
  return (
    <main className={styles.panel}>
      <h1 className="visually-hidden">Parts</h1>
      <Filters>
        <SearchField
          label="Number, description, MPN"
          value={search.q ?? ""}
          onChange={(q) => change({ q: q || undefined })}
        />
        <FilterSelect
          plain
          label="Category"
          any="All categories"
          value={search.category}
          options={categories.map((one) => [one.code, `${one.code} ${one.name}`])}
          onChange={(category) => change({ category })}
        />
      </Filters>
      <Loaded query={found}>
        {({ items, page, page_size, total }) => (
          <>
            {/* A new page of the list begins at its top. */}
            <ul key={page} className={styles.list} aria-busy={found.isPlaceholderData}>
              {items.map((part) => (
                <Row key={part.kpn} part={part} />
              ))}
            </ul>
            {total === 0 ? (
              <p className={styles.nothing}>
                <Muted>
                  {search.q || search.category
                    ? "Nothing matches."
                    : "No part has an approved symbol yet."}
                </Muted>
              </p>
            ) : (
              <Pager
                page={page}
                pageSize={page_size}
                total={total}
                one="part"
                onPage={(next) => setSearch((before) => ({ ...before, page: next }))}
              />
            )}
          </>
        )}
      </Loaded>
    </main>
  );
}

function Row({ part: { kpn, value, description } }: { part: ComponentRow }) {
  const [opened, setOpened] = useState(false);
  const { mutate, isPending, error } = useMutation({ mutationFn: () => place(kpn) });
  return (
    <li className={styles.row}>
      <details onToggle={(event) => setOpened(event.currentTarget.open)}>
        <summary>
          <ChevronRight size={14} aria-hidden />
          <span className={styles.names}>
            <strong>{kpn}</strong> {value}
          </span>{" "}
          {description !== value && <span className={styles.description}>{description}</span>}
        </summary>
        {opened && <Details kpn={kpn} />}
      </details>
      <IconButton
        icon={Plus}
        className={styles.place}
        label={`Place ${kpn} in the schematic`}
        hint="Place in the schematic"
        disabled={isPending}
        onClick={() => mutate()}
      />
      <ErrorText error={error} />
    </li>
  );
}

/** Asked for when somebody opens the row. */
function Details({ kpn }: { kpn: string }) {
  const found = useQuery(panelQueries.part(kpn));
  return (
    <div className={styles.details}>
      <Loaded query={found}>{(part) => <Shown part={part} />}</Loaded>
    </div>
  );
}

function Shown({ part }: { part: ComponentDetail }) {
  const { symbol, footprint, pads, footprint_installed, category, values, mpns } = part;
  return (
    <>
      <DrawingGroup items={[symbol, footprint]} pads={pads}>
        <div className={styles.drawings}>
          <DrawingTile title="Symbol" item={symbol} linked={false} />
          {footprint && (
            <DrawingTile title="Footprint" item={footprint} linked={false}>
              {!footprint_installed && <Muted>Is copied into the project</Muted>}
            </DrawingTile>
          )}
        </div>
      </DrawingGroup>
      <Facts>
        <Fact name="Category">{category}</Fact>
        {values.map(({ name, value }) => (
          <Fact key={name} name={name}>
            {value}
          </Fact>
        ))}
        {mpns.length > 0 && (
          <Fact name={mpns.length > 1 ? "MPNs" : "MPN"}>
            {mpns.map(({ manufacturer, mpn }) => (
              <div key={`${manufacturer} ${mpn}`}>
                {mpn} <Muted>{manufacturer}</Muted>
              </div>
            ))}
          </Fact>
        )}
      </Facts>
    </>
  );
}
