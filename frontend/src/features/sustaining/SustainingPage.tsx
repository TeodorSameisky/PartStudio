import { keepPreviousData, type UseQueryResult, useQuery } from "@tanstack/react-query";
import { getRouteApi, Link } from "@tanstack/react-router";
import { Plus } from "lucide-react";
import type { ReactNode } from "react";
import type { PartWithoutMpn, PriceListRow, RiskyPart } from "@/api";
import { useMay } from "@/app/session";
import { priceQueries } from "@/features/pricing/queries";
import { SupplierLink, Validity } from "@/features/pricing/Validity";
import { MpnLink, PartLink, ProductLink, Several } from "@/features/shared/Names";
import { count } from "@/format";
import { IconLink } from "@/ui/Button";
import { Loaded, Muted } from "@/ui/Feedback";
import { Banner, Page, Section } from "@/ui/Page";
import { Pager } from "@/ui/Pager";
import { Status } from "@/ui/Status";
import { type Column, Table } from "@/ui/Table";
import { Day } from "@/ui/Time";
import { type SustainingSearch, sustainingQueries } from "./queries";

const route = getRouteApi("/sustaining");

/** What somebody has to do so that products can still be built next year. */
export function SustainingPage() {
  const may = useMay();
  return (
    <Page title="Sustaining">
      <ChecksDue />
      {may("product.view") && <WithoutMpn />}
      <AtRisk />
      {may("cost.view") && <PriceLists />}
    </Page>
  );
}

function ChecksDue() {
  const { data } = useQuery(sustainingQueries.checksDue());
  if (!data?.mpns) return null;
  return (
    <Banner>
      {count(data.mpns, "MPN needs", "MPNs need")} a status check.{" "}
      <Link to="/mpns" search={{ due: true }}>
        Show {data.mpns === 1 ? "it" : "them"}
      </Link>
    </Banner>
  );
}

const withoutMpn: Column<PartWithoutMpn>[] = [
  { key: "kpn", header: "Part number", main: true, cell: (part) => <PartLink kpn={part.kpn} /> },
  { key: "description", header: "Description", cell: (part) => part.description },
  {
    key: "proposed",
    header: "Waiting for approval",
    cell: (part) => (
      <Several items={part.proposed} itemKey={(mpn) => mpn.id} none={<Muted>None</Muted>}>
        {(mpn) => (
          <>
            <MpnLink mpn={mpn} /> {mpn.manufacturer}
          </>
        )}
      </Several>
    ),
  },
  { key: "products", header: "Needed by", cell: (part) => <NeededBy part={part} /> },
];

function WithoutMpn() {
  const { missing: page } = route.useSearch();
  const found = useQuery({
    ...sustainingQueries.withoutMpn(page),
    placeholderData: keepPreviousData,
  });
  return (
    <Section
      title="Parts without an approved MPN"
      note="Products that are still made need them, but nobody can buy them."
    >
      <List
        label="Parts without an approved MPN"
        found={found}
        columns={withoutMpn}
        rowKey={(part) => part.kpn}
        empty="Every part of these products has an approved MPN."
        one="part"
        pages="missing"
      />
    </Section>
  );
}

const atRisk: Column<RiskyPart>[] = [
  { key: "kpn", header: "Part number", main: true, cell: (part) => <PartLink kpn={part.kpn} /> },
  { key: "description", header: "Description", cell: (part) => part.description },
  {
    key: "active",
    header: "Active MPNs",
    cell: (part) => (part.active > 0 ? part.active : <Status tone="bad">None left</Status>),
  },
  { key: "ending", header: "Being discontinued", cell: (part) => part.ending },
  { key: "products", header: "Needed by", cell: (part) => <NeededBy part={part} /> },
];

function AtRisk() {
  const { risk: page } = route.useSearch();
  const found = useQuery({
    ...sustainingQueries.atRisk(page),
    placeholderData: keepPreviousData,
  });
  return (
    <Section
      title="Parts with discontinued MPNs"
      note="Those with the fewest active MPNs come first. They need another source soon."
    >
      <List
        label="Parts with discontinued MPNs"
        found={found}
        columns={atRisk}
        rowKey={(part) => part.kpn}
        empty="No approved MPN is being discontinued."
        one="part"
        pages="risk"
      />
    </Section>
  );
}

function NeededBy({ part }: { part: PartWithoutMpn | RiskyPart }) {
  const nobody = "used" in part && part.used !== null && (
    <Muted>{part.used ? "Only discontinued products" : "No product"}</Muted>
  );
  return (
    <Several items={part.needed_by} itemKey={(product) => product.id} none={nobody}>
      {(product) => <ProductLink product={product} />}
    </Several>
  );
}

const lists: Column<PriceListRow>[] = [
  {
    key: "supplier",
    header: "Supplier",
    main: true,
    cell: (list) => <SupplierLink offer={list} />,
  },
  {
    key: "kind",
    header: "Source",
    cell: (list) => (list.kind === "ems" ? "EMS price" : "Offer"),
  },
  {
    key: "prices",
    header: "Prices for",
    cell: (list) =>
      [list.parts > 0 && count(list.parts, "part"), list.mpns > 0 && count(list.mpns, "MPN")]
        .filter(Boolean)
        .join(", "),
  },
  { key: "date", header: "Date", tight: true, cell: (list) => <Day at={list.offered_on} /> },
  { key: "valid", header: "Validity", cell: (list) => <Validity offer={list} /> },
];

function PriceLists() {
  const { lists: page } = route.useSearch();
  const may = useMay();
  const found = useQuery({ ...priceQueries.lists(page), placeholderData: keepPreviousData });
  return (
    <Section
      title="Price lists"
      tools={
        may("cost.edit") && (
          <IconLink to="/price-lists/new" icon={Plus} label="Import a price list" />
        )
      }
    >
      <List
        label="Price lists"
        found={found}
        columns={lists}
        rowKey={(list) => list.id}
        empty="No price list was imported yet."
        one="price list"
        pages="lists"
      />
    </Section>
  );
}

function List<Row>({
  label,
  found,
  columns,
  rowKey,
  empty,
  one,
  pages,
}: {
  label: string;
  found: UseQueryResult<{ items: Row[]; total: number; page: number; page_size: number }>;
  columns: Column<Row>[];
  rowKey: (row: Row) => string;
  empty: ReactNode;
  one: string;
  /** Where the address keeps the page of this list. */
  pages: keyof SustainingSearch;
}) {
  const navigate = route.useNavigate();
  return (
    <Loaded query={found}>
      {(data) => (
        <>
          <Table
            label={label}
            columns={columns}
            rows={data.items}
            rowKey={rowKey}
            busy={found.isPlaceholderData}
            empty={empty}
          />
          {data.total > data.page_size && (
            <Pager
              page={data.page}
              pageSize={data.page_size}
              total={data.total}
              one={one}
              onPage={(page) =>
                navigate({ search: (before) => ({ ...before, [pages]: page }), resetScroll: false })
              }
            />
          )}
        </>
      )}
    </Loaded>
  );
}
