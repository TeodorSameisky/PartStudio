import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { getRouteApi, Link } from "@tanstack/react-router";
import { Plus } from "lucide-react";
import type { PcbRow } from "@/api";
import { useMay } from "@/app/session";
import { Pictured, ProductLink, RevisionLink, Several, Sub } from "@/features/shared/Names";
import { pictureOf } from "@/features/shared/Picture";
import { Button, IconLink } from "@/ui/Button";
import { Loaded, Muted } from "@/ui/Feedback";
import { Filters, SearchField } from "@/ui/Field";
import { Page } from "@/ui/Page";
import { Pager } from "@/ui/Pager";
import { type Column, Table } from "@/ui/Table";
import { pcbQueries } from "./queries";

const route = getRouteApi("/pcbs");

const columns: Column<PcbRow>[] = [
  {
    key: "name",
    header: "Name",
    main: true,
    cell: (pcb) => (
      <Pictured source={pictureOf("pcbs", pcb)}>
        <Link to="/pcbs/$id" params={{ id: pcb.id }}>
          {pcb.name}
        </Link>
        {pcb.description && <Sub>{pcb.description}</Sub>}
      </Pictured>
    ),
  },
  {
    key: "released",
    header: "Released revision",
    cell: (pcb) =>
      pcb.released ? <RevisionLink revision={pcb.released} /> : <Muted>None yet</Muted>,
  },
  {
    key: "drafts",
    header: "Not released yet",
    cell: (pcb) => (
      <Several items={pcb.drafts} itemKey={(revision) => revision.id}>
        {(revision) => <RevisionLink revision={revision} />}
      </Several>
    ),
  },
  {
    key: "products",
    header: "Used in",
    cell: (pcb) => (
      <Several items={pcb.products} itemKey={(product) => product.id}>
        {(product) => <ProductLink product={product} />}
      </Several>
    ),
  },
];

export function PcbList() {
  const search = route.useSearch();
  const navigate = route.useNavigate();
  const may = useMay();
  const found = useQuery({ ...pcbQueries.list(search), placeholderData: keepPreviousData });
  return (
    <Page
      title="PCBs"
      size="fill"
      tools={may("product.edit") && <IconLink to="/pcbs/new" icon={Plus} label="New PCB" />}
    >
      <Filters>
        <SearchField
          label="Name, description"
          value={search.q ?? ""}
          onChange={(q) => navigate({ search: { q: q || undefined }, replace: true })}
        />
      </Filters>
      <Loaded query={found}>
        {(data) => (
          <>
            <Table
              fill
              middle
              label="PCBs"
              columns={columns}
              rows={data.items}
              rowKey={(pcb) => pcb.id}
              busy={found.isPlaceholderData}
              empty={
                search.q ? (
                  <>
                    No PCB matches.{" "}
                    <Button look="text" onClick={() => navigate({ search: {} })}>
                      Show all
                    </Button>
                  </>
                ) : (
                  "There are no PCBs yet."
                )
              }
            />
            <Pager
              page={data.page}
              pageSize={data.page_size}
              total={data.total}
              one="PCB"
              onPage={(page) => navigate({ search: (before) => ({ ...before, page }) })}
            />
          </>
        )}
      </Loaded>
    </Page>
  );
}
