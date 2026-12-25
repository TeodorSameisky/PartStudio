import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { getRouteApi, Link } from "@tanstack/react-router";
import type { ManufacturerRow, NamedRef } from "@/api";
import { Several, Sub } from "@/features/shared/Names";
import { Loaded } from "@/ui/Feedback";
import { Filters, SearchField } from "@/ui/Field";
import { Page } from "@/ui/Page";
import { Pager } from "@/ui/Pager";
import { type Column, Table } from "@/ui/Table";
import { MpnTabs } from "./MpnTabs";
import { manufacturerQueries } from "./queries";

const route = getRouteApi("/manufacturers");

export function ManufacturerLink({ maker }: { maker: NamedRef }) {
  return (
    <Link to="/manufacturers/$id" params={{ id: maker.id }}>
      {maker.name}
    </Link>
  );
}

const columns: Column<ManufacturerRow>[] = [
  {
    key: "name",
    header: "Name",
    main: true,
    cell: (maker) => (
      <>
        <ManufacturerLink maker={maker} />
        {maker.similar.length > 0 && (
          <Sub>
            Looks like{" "}
            <Several items={maker.similar} itemKey={(one) => one.id}>
              {(one) => <ManufacturerLink maker={one} />}
            </Several>
          </Sub>
        )}
      </>
    ),
  },
  {
    key: "spellings",
    header: "Other spellings",
    cell: (maker) => maker.spellings.filter((one) => one !== maker.name).join(", "),
  },
  { key: "mpns", header: "MPNs", numeric: true, cell: (maker) => maker.mpns },
];

export function ManufacturerList() {
  const search = route.useSearch();
  const navigate = route.useNavigate();
  const found = useQuery({
    ...manufacturerQueries.list(search),
    placeholderData: keepPreviousData,
  });
  return (
    <Page title="Manufacturers" size="fill" tabs={<MpnTabs />}>
      <Filters>
        <SearchField
          label="Name in any spelling"
          value={search.q ?? ""}
          onChange={(q) => navigate({ search: { q: q || undefined }, replace: true })}
        />
      </Filters>
      <Loaded query={found}>
        {(data) => (
          <>
            <Table
              fill
              label="Manufacturers"
              columns={columns}
              rows={data.items}
              rowKey={(maker) => maker.id}
              busy={found.isPlaceholderData}
              empty={
                search.q
                  ? "No manufacturer matches."
                  : "Manufacturers appear here with their first MPN."
              }
            />
            <Pager
              page={data.page}
              pageSize={data.page_size}
              total={data.total}
              one="manufacturer"
              onPage={(page) => navigate({ search: (before) => ({ ...before, page }) })}
            />
          </>
        )}
      </Loaded>
    </Page>
  );
}
