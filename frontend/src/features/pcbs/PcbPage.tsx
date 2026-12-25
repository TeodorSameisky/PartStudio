import { useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link, useNavigate } from "@tanstack/react-router";
import { FolderGit2, History as HistoryIcon, Pencil, Plus } from "lucide-react";
import { api, type PcbDetail, type PcbRevisionRow, read } from "@/api";
import { History } from "@/features/shared/History";
import { ProductLink } from "@/features/shared/Names";
import { ChangePicture, Picture } from "@/features/shared/Picture";
import { ReleaseStatus } from "@/features/shared/States";
import { ExternalIcon, IconButton, IconLink } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { Muted } from "@/ui/Feedback";
import { Columns, Page, Section } from "@/ui/Page";
import { type Column, Table } from "@/ui/Table";
import { Day } from "@/ui/Time";
import { pcbQueries } from "./queries";
import { nextName, RevisionForm } from "./RevisionForm";

const route = getRouteApi("/pcbs/$id");
const historyRoute = getRouteApi("/pcbs/$id/history");

const columns: Column<PcbRevisionRow>[] = [
  {
    key: "name",
    header: "Revision",
    main: true,
    tight: true,
    cell: (revision) => (
      <Link to="/pcb-revisions/$id" params={{ id: revision.id }}>
        {revision.name}
      </Link>
    ),
  },
  {
    key: "state",
    header: "Status",
    tight: true,
    cell: (revision) => <ReleaseStatus state={revision.state} replaced={revision.replaced} />,
  },
  { key: "notes", header: "What is new", cell: (revision) => revision.notes },
  { key: "ref", header: "Tag or commit", cell: (revision) => revision.repository_ref },
  {
    key: "released",
    header: "Released",
    cell: (revision) =>
      revision.state === "approved" &&
      revision.decided_at &&
      revision.decided_by && (
        <>
          <Day at={revision.decided_at} /> by {revision.decided_by.name}
        </>
      ),
  },
];

export function PcbPage() {
  const { id } = route.useParams();
  const { data: pcb } = useSuspenseQuery(pcbQueries.one(id));
  return (
    <Page
      title={pcb.name}
      lead={pcb.description}
      trail={[
        <Link key="pcbs" to="/pcbs">
          PCBs
        </Link>,
      ]}
      tools={
        <>
          {pcb.repository_url && (
            <ExternalIcon
              icon={FolderGit2}
              href={pcb.repository_url}
              target="_blank"
              rel="noreferrer"
              label="Repository"
            />
          )}
          {pcb.can_edit && (
            <>
              <IconLink to="/pcbs/$id/edit" params={{ id }} icon={Pencil} label="Edit" />
              <ChangePicture area="pcbs" item={pcb} />
            </>
          )}
          <IconLink to="/pcbs/$id/history" params={{ id }} icon={HistoryIcon} label="History" />
        </>
      }
    >
      <Columns facts={<Facts pcb={pcb} />}>
        <Revisions pcb={pcb} />
      </Columns>
    </Page>
  );
}

function Facts({ pcb }: { pcb: PcbDetail }) {
  return (
    <>
      {pcb.picture && (
        <Section title="Picture">
          <Picture area="pcbs" item={pcb} />
        </Section>
      )}
      <Section title="Used in">
        {pcb.products.length === 0 && <Muted>No product.</Muted>}
        <ul>
          {pcb.products.map((product) => (
            <li key={product.id}>
              <ProductLink product={product} /> × {product.quantity}
            </li>
          ))}
        </ul>
      </Section>
    </>
  );
}

function Revisions({ pcb }: { pcb: PcbDetail }) {
  const navigate = useNavigate();
  const form = (
    <RevisionForm
      initial={{ name: nextName(pcb.revisions), notes: "", repository_ref: "" }}
      button="Create"
      send={(body) =>
        read(
          api.POST("/api/v1/pcbs/{pcb_id}/revisions", {
            params: { path: { pcb_id: pcb.id } },
            body,
          }),
        )
      }
      done={({ id }) => navigate({ to: "/pcb-revisions/$id", params: { id } })}
    />
  );
  if (pcb.revisions.length === 0 && pcb.can_edit) {
    return (
      <Section title="First revision" note="Its BOM and files are uploaded in the next step.">
        {form}
      </Section>
    );
  }
  return (
    <Section
      title="Revisions"
      tools={
        pcb.can_edit && (
          <Dialog
            trigger={<IconButton icon={Plus} label="New revision" />}
            title={`New revision of ${pcb.name}`}
            text="Its BOM and files are uploaded in the next step."
          >
            {form}
          </Dialog>
        )
      }
    >
      <Table
        label="Revisions"
        columns={columns}
        rows={pcb.revisions}
        rowKey={(revision) => revision.id}
        empty="No revision yet."
      />
    </Section>
  );
}

export function PcbHistory() {
  const { id } = historyRoute.useParams();
  const { page } = historyRoute.useSearch();
  const navigate = historyRoute.useNavigate();
  const { data: pcb } = useSuspenseQuery(pcbQueries.one(id));
  return (
    <Page
      title={`History of ${pcb.name}`}
      trail={[
        <Link key="pcbs" to="/pcbs">
          PCBs
        </Link>,
        <Link key="pcb" to="/pcbs/$id" params={{ id }}>
          {pcb.name}
        </Link>,
      ]}
    >
      <History
        of={pcb.name}
        query={pcbQueries.history(id, page)}
        onPage={(next) => navigate({ search: { page: next } })}
      />
    </Page>
  );
}
