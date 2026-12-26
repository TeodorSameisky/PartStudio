import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { getRouteApi, Link } from "@tanstack/react-router";
import type { LibraryRow } from "@/api";
import { useMay } from "@/app/session";
import { Pictured, Sub } from "@/features/shared/Names";
import { StateStatus } from "@/features/shared/States";
import { count } from "@/format";
import { itemKinds } from "@/labels";
import { Button } from "@/ui/Button";
import { Loaded, Muted } from "@/ui/Feedback";
import { FilterSelect, Filters, optionsOf, SearchField } from "@/ui/Field";
import { Page } from "@/ui/Page";
import { Pager } from "@/ui/Pager";
import { type Column, Table } from "@/ui/Table";
import { AddToLibrary } from "./AddFiles";
import { drawingOf } from "./Drawing";
import { cadQueries, type LibrarySearch } from "./queries";

const route = getRouteApi("/library");

const columns: Column<LibraryRow>[] = [
  {
    key: "name",
    header: "Name",
    main: true,
    cell: (item) => (
      <Pictured whole source={drawingOf({ id: item.version, drawing: item.drawing })}>
        <Link to="/library/$id" params={{ id: item.id }}>
          {item.name}
        </Link>
        {item.description && <Sub>{item.description}</Sub>}
      </Pictured>
    ),
  },
  { key: "kind", header: "Type", tight: true, cell: (item) => itemKinds[item.kind] },
  {
    key: "connections",
    header: "Connections",
    tight: true,
    cell: (item) => count(item.connections, item.kind === "symbol" ? "pin" : "pad"),
  },
  {
    key: "parts",
    header: "Used by",
    tight: true,
    cell: (item) => (item.parts > 0 ? count(item.parts, "part") : <Muted>No part</Muted>),
  },
  { key: "state", header: "Approval", cell: (item) => <StateStatus state={item.state} /> },
];

/** All symbols and footprints. */
export function LibraryList() {
  const search = route.useSearch();
  const navigate = route.useNavigate();
  const may = useMay();
  const found = useQuery({ ...cadQueries.library(search), placeholderData: keepPreviousData });
  const change = (changes: LibrarySearch) =>
    navigate({ search: (before) => ({ ...before, page: undefined, ...changes }), replace: true });
  const filtered = Object.values(search).some((value) => value !== undefined);
  return (
    <Page title="CAD data" size="fill" tools={may("cad.edit") && <AddToLibrary />}>
      <Filters>
        <SearchField
          label="Name, description"
          value={search.q ?? ""}
          onChange={(q) => change({ q: q || undefined })}
        />
        <FilterSelect
          plain
          label="Type"
          any="Symbols and footprints"
          value={search.kind}
          options={optionsOf(itemKinds)}
          onChange={(kind) => change({ kind })}
        />
        <FilterSelect
          plain
          label="Use"
          any="Used or not"
          value={search.unused ? "unused" : undefined}
          options={[["unused", "Used by no part"]]}
          onChange={(value) => change({ unused: value ? true : undefined })}
        />
      </Filters>
      <Loaded query={found}>
        {(data) => (
          <>
            <Table
              fill
              middle
              label="Symbols and footprints"
              columns={columns}
              rows={data.items}
              rowKey={(item) => item.id}
              busy={found.isPlaceholderData}
              empty={
                filtered ? (
                  <>
                    Nothing matches.{" "}
                    <Button look="text" onClick={() => navigate({ search: {} })}>
                      Remove all filters
                    </Button>
                  </>
                ) : (
                  "There are no symbols and footprints yet."
                )
              }
            />
            <Pager
              page={data.page}
              pageSize={data.page_size}
              total={data.total}
              one="entry"
              many="entries"
              onPage={(page) => navigate({ search: (before) => ({ ...before, page }) })}
            />
          </>
        )}
      </Loaded>
    </Page>
  );
}
