import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { getRouteApi } from "@tanstack/react-router";
import { Plus } from "lucide-react";
import type { MpnRow } from "@/api";
import { useMay } from "@/app/session";
import { MpnName, Sub } from "@/features/shared/Names";
import { MpnStatusText, RohsText, StateStatus } from "@/features/shared/States";
import { count } from "@/format";
import { mpnStates, mpnStatuses, rohs } from "@/labels";
import { Button, IconLink } from "@/ui/Button";
import { ErrorText, Loading, Muted } from "@/ui/Feedback";
import { FilterSelect, Filters, optionsOf, SearchField } from "@/ui/Field";
import { Page } from "@/ui/Page";
import { Pager } from "@/ui/Pager";
import { type Column, Table } from "@/ui/Table";
import { Day } from "@/ui/Time";
import { MpnTabs } from "./MpnTabs";
import { type MpnSearch, mpnQueries } from "./queries";

const route = getRouteApi("/mpns");

const columns: Column<MpnRow>[] = [
  { key: "mpn", header: "MPN", main: true, cell: (mpn) => <MpnName mpn={mpn} /> },
  { key: "manufacturer", header: "Manufacturer", cell: (mpn) => mpn.manufacturer },
  { key: "description", header: "Description", cell: (mpn) => mpn.description },
  {
    key: "status",
    header: "Status",
    cell: (mpn) => (
      <>
        <MpnStatusText status={mpn.status} until={mpn.last_buy_date} />
        {mpn.check_due && (
          <Sub>
            {mpn.checked_at ? (
              <>
                Last checked on <Day at={mpn.checked_at} />
              </>
            ) : (
              "Never checked"
            )}
          </Sub>
        )}
      </>
    ),
  },
  { key: "rohs", header: "RoHS", cell: (mpn) => <RohsText value={mpn.rohs} /> },
  {
    key: "used",
    header: "Used by",
    tight: true,
    cell: (mpn) => (mpn.used_by > 0 ? count(mpn.used_by, "part") : <Muted>No part</Muted>),
  },
  { key: "state", header: "Approval", cell: (mpn) => <StateStatus state={mpn.state} /> },
];

export function MpnList() {
  const search = route.useSearch();
  const navigate = route.useNavigate();
  const may = useMay();
  const found = useQuery({ ...mpnQueries.list(search), placeholderData: keepPreviousData });
  const change = (changes: MpnSearch) =>
    navigate({ search: (before) => ({ ...before, page: undefined, ...changes }), replace: true });
  const filtered = Object.values(search).some((value) => value !== undefined);

  return (
    <Page
      title="MPNs"
      size="fill"
      tabs={<MpnTabs />}
      tools={may("source.draft") && <IconLink to="/mpns/new" icon={Plus} label="New MPN" />}
    >
      <Filters>
        <SearchField
          label="MPN, manufacturer, description"
          value={search.q ?? ""}
          onChange={(q) => change({ q: q || undefined })}
        />
        <FilterSelect
          plain
          label="Approval"
          any="Any approval"
          value={search.state}
          options={optionsOf(mpnStates)}
          onChange={(state) => change({ state })}
        />
        <FilterSelect
          plain
          label="Status"
          any="Any status"
          value={search.status}
          options={optionsOf(mpnStatuses)}
          onChange={(status) => change({ status })}
        />
        <FilterSelect
          plain
          label="RoHS"
          any="Any RoHS"
          value={search.rohs}
          options={optionsOf(rohs)}
          onChange={(value) => change({ rohs: value })}
        />
        <FilterSelect
          plain
          label="Made"
          any="Standard and custom"
          value={search.custom_made === undefined ? undefined : search.custom_made ? "yes" : "no"}
          options={[
            ["no", "Standard"],
            ["yes", "To our specification"],
          ]}
          onChange={(value) => change({ custom_made: value ? value === "yes" : undefined })}
        />
        <FilterSelect
          plain
          label="Status check"
          any="Any status check"
          value={search.due ? "due" : undefined}
          options={[["due", "Check is due"]]}
          onChange={(value) => change({ due: value ? true : undefined })}
        />
      </Filters>
      {found.error ? (
        <ErrorText error={found.error} />
      ) : !found.data ? (
        <Loading />
      ) : (
        <>
          <Table
            fill
            label="MPNs"
            columns={columns}
            rows={found.data.items}
            rowKey={(mpn) => mpn.id}
            busy={found.isPlaceholderData}
            empty={
              filtered ? (
                <>
                  No MPN matches.{" "}
                  <Button look="text" onClick={() => navigate({ search: {} })}>
                    Remove all filters
                  </Button>
                </>
              ) : (
                "There are no MPNs yet."
              )
            }
          />
          <Pager
            page={found.data.page}
            pageSize={found.data.page_size}
            total={found.data.total}
            one="MPN"
            onPage={(page) => navigate({ search: (before) => ({ ...before, page }) })}
          />
        </>
      )}
    </Page>
  );
}
