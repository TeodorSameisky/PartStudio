import { keepPreviousData, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link } from "@tanstack/react-router";
import type { ItemVersionInfo, LibraryItemDetail, LibraryVersionRow, PartName, Pin } from "@/api";
import { PartLink, Sub } from "@/features/shared/Names";
import { StateStatus } from "@/features/shared/States";
import { formatLengths } from "@/format";
import { itemKinds } from "@/labels";
import { Loaded, Muted } from "@/ui/Feedback";
import { Columns, Fact, Facts, Page, Section } from "@/ui/Page";
import { Pager } from "@/ui/Pager";
import { type Column, Table } from "@/ui/Table";
import { Day } from "@/ui/Time";
import { NewVersion } from "./AddFiles";
import styles from "./Cad.module.css";
import { ConventionSection } from "./Convention";
import { Caption, Drawing, DrawingGroup } from "./Drawing";
import { PinText } from "./PinText";
import { cadQueries } from "./queries";
import { DownloadIcon, Model, mountingOf, Tiles } from "./Tiles";

const route = getRouteApi("/library/$id");

/** One symbol or footprint: how it looks, its versions and the parts that use it. */
export function LibraryItem() {
  const { id } = route.useParams();
  const { data: item } = useSuspenseQuery(cadQueries.item(id));
  const { shown } = item;
  return (
    <Page
      title={item.name}
      lead={shown.description}
      trail={[
        <Link key="library" to="/library">
          CAD data
        </Link>,
        <Link key="kind" to="/library" search={{ kind: item.kind }}>
          {itemKinds[item.kind]}s
        </Link>,
      ]}
      meta={shown.approved ? <StateStatus state="approved" /> : <Muted>Not approved yet</Muted>}
      tools={
        <>
          {item.can_edit && (
            <NewVersion
              id={id}
              name={item.name}
              hint={
                item.kind === "symbol"
                  ? "A file with the symbol of this name"
                  : "The footprint, its 3D model as a STEP file, or both"
              }
            />
          )}
          {item.can_download && <DownloadIcon item={shown} />}
        </>
      }
    >
      <Columns facts={<ItemFacts item={shown} />}>
        <DrawingGroup items={[shown]}>
          <div className={styles.shown}>
            <Tiles pairs>
              <Drawing item={shown} />
              {shown.footprint && <Model item={shown} />}
            </Tiles>
            <Caption item={shown} />
          </div>
          <ConventionSection item={shown} />
        </DrawingGroup>
        <UsedBy item={item} />
        <Section title="Versions">
          <Table
            label="Versions"
            columns={versions}
            rows={item.versions}
            rowKey={(row) => row.id}
          />
        </Section>
        {shown.symbol && (
          <Section title="Pins">
            <Table
              long
              label="Pins"
              columns={shown.symbol.units > 1 ? [...pins, unit] : pins}
              rows={shown.symbol.pins}
              rowKey={(pin) => `${pin.unit} ${pin.number} ${pin.name}`}
            />
          </Section>
        )}
      </Columns>
    </Page>
  );
}

function ItemFacts({ item: { symbol, footprint } }: { item: ItemVersionInfo }) {
  return (
    <Section title="Details">
      <Facts>
        {symbol && (
          <>
            <Fact name="Reference">{symbol.reference}</Fact>
            <Fact name="Pins">{symbol.pins.length}</Fact>
            {symbol.units > 1 && <Fact name="Units">{symbol.units}</Fact>}
          </>
        )}
        {footprint && (
          <>
            <Fact name="Pads">
              {footprint.pads} {mountingOf(footprint)}
            </Fact>
            {footprint.holes > 0 && <Fact name="Other holes">{footprint.holes}</Fact>}
            {footprint.pitch !== null && (
              <Fact name="Pitch">{formatLengths([footprint.pitch])}</Fact>
            )}
            {footprint.size && <Fact name="Courtyard">{formatLengths(footprint.size)}</Fact>}
            {footprint.model && (
              <Fact name="3D model">
                {footprint.model.name}
                {footprint.model.size && <Sub>{formatLengths(footprint.model.size)}</Sub>}
              </Fact>
            )}
          </>
        )}
      </Facts>
    </Section>
  );
}

const pins: Column<Pin>[] = [
  { key: "number", header: "Number", main: true, tight: true, cell: (pin) => pin.number },
  { key: "name", header: "Name", cell: (pin) => <PinText>{pin.name}</PinText> },
  { key: "type", header: "Type", cell: (pin) => pin.type.replaceAll("_", " ") },
];

const unit: Column<Pin> = {
  key: "unit",
  header: "Unit",
  cell: (pin) => pin.unit || "All",
};

const parts: Column<PartName>[] = [
  {
    key: "kpn",
    header: "Part",
    main: true,
    tight: true,
    cell: ({ kpn }) => <PartLink kpn={kpn} />,
  },
  { key: "description", header: "Description", cell: (part) => part.description },
];

function UsedBy({ item }: { item: LibraryItemDetail }) {
  const { page } = route.useSearch();
  const navigate = route.useNavigate();
  const found = useQuery({
    ...cadQueries.itemParts(item.id, page),
    placeholderData: keepPreviousData,
  });
  return (
    <Section title="Used by">
      <Loaded query={found}>
        {(data) => (
          <>
            <Table
              label="Parts that use it"
              columns={parts}
              rows={data.items}
              rowKey={({ kpn }) => kpn}
              empty="No part uses it."
            />
            {data.total > data.page_size && (
              <Pager
                page={data.page}
                pageSize={data.page_size}
                total={data.total}
                one="part"
                onPage={(next) => navigate({ search: { page: next } })}
              />
            )}
          </>
        )}
      </Loaded>
    </Section>
  );
}

const versions: Column<LibraryVersionRow>[] = [
  {
    key: "number",
    header: "Version",
    main: true,
    tight: true,
    cell: (row) => <Link to={row.change.link}>Version {row.number}</Link>,
  },
  {
    key: "state",
    header: "Status",
    cell: (row) => <StateStatus state={row.state} replaced={row.replaced} />,
  },
  { key: "change", header: "Change", cell: (row) => row.change.name },
  {
    key: "created",
    header: "Made by",
    cell: (row) => (
      <>
        {row.created_by.name}
        <Sub>
          <Day at={row.created_at} />
        </Sub>
      </>
    ),
  },
  {
    key: "decided",
    header: "Decided by",
    cell: (row) =>
      row.decided_by &&
      row.decided_at && (
        <>
          {row.decided_by.name}
          <Sub>
            <Day at={row.decided_at} />
          </Sub>
        </>
      ),
  },
];
