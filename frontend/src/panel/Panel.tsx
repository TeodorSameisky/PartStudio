import { Tooltip } from "@base-ui/react/tooltip";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { ChevronRight, Plus } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import {
  type ComponentDetail,
  type ComponentFiles,
  type ItemVersionInfo,
  type TrialRow,
  whenSignedOut,
} from "@/api";
import { DrawingGroup } from "@/features/cad/Drawing";
import { DrawingTile } from "@/features/cad/Tiles";
import { StateStatus } from "@/features/shared/States";
import { Button, ExternalButton, IconButton } from "@/ui/Button";
import { ErrorText, Loaded, Muted } from "@/ui/Feedback";
import { FilterSelect, Filters, SearchField } from "@/ui/Field";
import { Fact, Facts } from "@/ui/Page";
import { Pager } from "@/ui/Pager";
import { Status } from "@/ui/Status";
import { Tabs } from "@/ui/Tabs";
import { isInKicad, place, signIn, wantsSignIn } from "./kicad";
import styles from "./Panel.module.css";
import { files, type PanelSearch, panelQueries } from "./queries";

/**
 * The approved parts and those in review, narrow enough for the side of KiCad's schematic editor.
 * It has no links: KiCad would open them in this place, and there is no way back.
 */
export function Panel() {
  const [signedOut, setSignedOut] = useState(false);
  useEffect(() => whenSignedOut(() => setSignedOut(true)), []);
  if (!isInKicad()) return <Elsewhere />;
  if (signedOut) return <SignIn />;
  return (
    <Tooltip.Provider delay={400}>
      <main className={styles.panel}>
        <h1 className="visually-hidden">PartStudio</h1>
        <Tabs
          label="What to place"
          tabs={[
            { key: "parts", name: "Parts", content: <Parts /> },
            { key: "reviews", name: <ReviewsName />, content: <Reviews /> },
          ]}
        />
      </main>
    </Tooltip.Provider>
  );
}

/** Somebody has opened the address of the panel in a browser. */
function Elsewhere() {
  return (
    <main className={styles.message}>
      <h1>This page belongs in KiCad</h1>
      <p>There it shows the parts that can be placed in the schematic.</p>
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

// --- Approved parts ----------------------------------------------------------

function Parts() {
  const [search, setSearch] = useState<PanelSearch>({});
  const found = useQuery({ ...panelQueries.parts(search), placeholderData: keepPreviousData });
  const { data: categories = [] } = useQuery(panelQueries.categories());
  // Another filter starts at the first page.
  const change = (changes: PanelSearch) =>
    setSearch((before) => ({ ...before, page: undefined, ...changes }));
  return (
    <>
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
              {items.map(({ kpn, value, description }) => (
                <Row
                  key={kpn}
                  kpn={kpn}
                  name={value}
                  description={description !== value && description}
                  files={() => files.part(kpn)}
                >
                  <PartDetails kpn={kpn} />
                </Row>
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
    </>
  );
}

function PartDetails({ kpn }: { kpn: string }) {
  const found = useQuery(panelQueries.part(kpn));
  return <Loaded query={found}>{(part) => <Details part={part} />}</Loaded>;
}

// --- In review ---------------------------------------------------------------

function ReviewsName() {
  const { data } = useQuery(panelQueries.trials());
  const waiting = data?.waiting.length ?? 0;
  return (
    <>
      Reviews{" "}
      {waiting > 0 && (
        <span className={styles.number}>
          {waiting} <span className="visually-hidden">waiting for you</span>
        </span>
      )}
    </>
  );
}

/** The same lists as on the page of all reviews. People decide there, not here. */
function Reviews() {
  const found = useQuery(panelQueries.trials());
  return (
    <Loaded query={found}>
      {({ waiting, others, own }) =>
        waiting.length + others.length + own.length === 0 ? (
          <p className={styles.nothing}>
            <Muted>Nothing that can be placed is waiting for you.</Muted>
          </p>
        ) : (
          <>
            <p className={styles.note}>
              <Muted>
                Place a part to try it. Press D on it to open its review in the browser.
              </Muted>
            </p>
            <div className={styles.list}>
              <Trials title="Waiting for you" trials={waiting} />
              <Trials title="Sent to someone else" trials={others} />
              <Trials title="Your own work" own trials={own} />
            </div>
          </>
        )
      }
    </Loaded>
  );
}

function Trials({
  title,
  own = false,
  trials,
}: {
  title: string;
  /** Can be drafts too. */
  own?: boolean;
  trials: TrialRow[];
}) {
  if (trials.length === 0) return null;
  return (
    <section className={styles.group}>
      <h2>{title}</h2>
      <ul>
        {trials.map((trial) => (
          <Row
            key={`${trial.id} ${trial.kpn}`}
            kpn={trial.kpn}
            name={trial.what}
            description={trial.description}
            status={own && <TrialState trial={trial} />}
            files={() => files.trial(trial)}
          >
            <TrialDetails trial={trial} />
          </Row>
        ))}
      </ul>
    </section>
  );
}

function TrialState({ trial: { state, returned } }: { trial: TrialRow }) {
  return returned ? <Status tone="bad">Returned</Status> : <StateStatus state={state} />;
}

function TrialDetails({ trial }: { trial: TrialRow }) {
  const found = useQuery(panelQueries.trial(trial));
  return (
    <Loaded query={found}>
      {(part) => (
        <>
          {part.reason && part.reason !== trial.what && <p>{part.reason}</p>}
          <Details part={part} about={(item) => !item.approved && <New number={item.number} />} />
        </>
      )}
    </Loaded>
  );
}

function New({ number = 1 }: { number?: number }) {
  return <Status tone="wait">{number > 1 ? `New version ${number}` : "New"}</Status>;
}

// --- Both --------------------------------------------------------------------

interface RowProps {
  kpn: string;
  /** Stands beside the number. */
  name: string;
  description: ReactNode;
  status?: ReactNode;
  files: () => Promise<ComponentFiles>;
  /** The details, which are asked for when somebody opens the row. */
  children: ReactNode;
}

function Row({ kpn, name, description, status, files, children }: RowProps) {
  const [opened, setOpened] = useState(false);
  const { mutate, isPending, error } = useMutation({
    mutationFn: async () => place(await files()),
  });
  return (
    <li className={styles.row}>
      <details onToggle={(event) => setOpened(event.currentTarget.open)}>
        <summary>
          <ChevronRight size={14} aria-hidden />
          <span className={styles.names}>
            <strong>{kpn}</strong> {name}
          </span>{" "}
          {status} {description && <span className={styles.description}>{description}</span>}
        </summary>
        {opened && <div className={styles.details}>{children}</div>}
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

function Details({
  part,
  about,
}: {
  part: ComponentDetail;
  /** What there is to say about a drawing in a review. */
  about?: (item: ItemVersionInfo) => ReactNode;
}) {
  const { symbol, footprint, pads, footprint_installed, category, values, mpns } = part;
  return (
    <>
      <DrawingGroup items={[symbol, footprint]} pads={pads}>
        <div className={styles.drawings}>
          <DrawingTile title="Symbol" item={symbol} linked={false}>
            {about?.(symbol)}
          </DrawingTile>
          {footprint && (
            <DrawingTile title="Footprint" item={footprint} linked={false}>
              {about
                ? about(footprint)
                : !footprint_installed && <Muted>Is copied into the project</Muted>}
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
            {mpns.map(({ manufacturer, mpn, approved }) => (
              <div key={`${manufacturer} ${mpn}`}>
                {mpn} <Muted>{manufacturer}</Muted> {!approved && <New />}
              </div>
            ))}
          </Fact>
        )}
      </Facts>
    </>
  );
}
