import { useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link } from "@tanstack/react-router";
import type { PartRevisionRow } from "@/api";
import { History } from "@/features/shared/History";
import { Sub } from "@/features/shared/Names";
import { StateStatus } from "@/features/shared/States";
import { count } from "@/format";
import { Page, Section } from "@/ui/Page";
import { type Column, Table } from "@/ui/Table";
import { Day } from "@/ui/Time";
import { partQueries } from "./queries";

const route = getRouteApi("/parts/$kpn/history");

const columns: Column<PartRevisionRow>[] = [
  {
    key: "number",
    header: "Revision",
    main: true,
    tight: true,
    cell: (row) => (
      <>
        <Link to="/reviews/$kind/$id" params={{ kind: "part_revision", id: row.id }}>
          Revision {row.number}
        </Link>
        {row.comments > 0 && <Sub>{count(row.comments, "comment")}</Sub>}
      </>
    ),
  },
  {
    key: "state",
    header: "Status",
    cell: (row) => <StateStatus state={row.state} replaced={row.replaced} />,
  },
  { key: "description", header: "Description", cell: (row) => row.description },
  { key: "reason", header: "Change", cell: (row) => row.change_reason },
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
            {row.decision_note && `: ${row.decision_note}`}
          </Sub>
        </>
      ),
  },
];

export function PartHistory() {
  const { kpn } = route.useParams();
  const { page } = route.useSearch();
  const navigate = route.useNavigate();
  const { data: revisions } = useSuspenseQuery(partQueries.revisions(kpn));
  return (
    <Page
      title={`History of ${kpn}`}
      trail={[
        <Link key="parts" to="/parts">
          Parts
        </Link>,
        <Link key="part" to="/parts/$kpn" params={{ kpn }}>
          {kpn}
        </Link>,
      ]}
    >
      <Section title="Revisions">
        <Table label="Revisions" columns={columns} rows={revisions} rowKey={(row) => row.id} />
      </Section>
      <Section title="Changes">
        <History
          of={kpn}
          level={3}
          query={partQueries.history(kpn, page)}
          onPage={(next) => navigate({ search: { page: next } })}
        />
      </Section>
    </Page>
  );
}
