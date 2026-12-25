/** Everything about a revision besides its BOM: tabs that load only when somebody opens them. */
import { keepPreviousData, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi } from "@tanstack/react-router";
import { Download, Plus } from "lucide-react";
import {
  api,
  asForm,
  asUpload,
  type BomDownloadRow,
  type PcbFileKind,
  type PcbRevisionDetail,
  read,
} from "@/api";
import { useMay } from "@/app/session";
import { CostFilters, PartsCostView } from "@/features/pricing/Cost";
import { Purchases } from "@/features/pricing/Purchases";
import { priceQueries } from "@/features/pricing/queries";
import { HealthView } from "@/features/shared/Health";
import { pcbFileKinds } from "@/labels";
import { Actions, Button, ExternalIcon, IconButton } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { Loaded } from "@/ui/Feedback";
import { FileField, FilterSelect, Filters, optionsOf, SelectField } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";
import { Section } from "@/ui/Page";
import { Person } from "@/ui/People";
import { type Column, Table } from "@/ui/Table";
import { Moment } from "@/ui/Time";
import { Comparison } from "./Comparison";
import { Files } from "./Files";
import { revisionQueries } from "./queries";

const healthRoute = getRouteApi("/pcb-revisions/$id/health");
const costRoute = getRouteApi("/pcb-revisions/$id/cost");
const filesRoute = getRouteApi("/pcb-revisions/$id/files");
const changesRoute = getRouteApi("/pcb-revisions/$id/changes");
const downloadsRoute = getRouteApi("/pcb-revisions/$id/downloads");

export function RevisionHealth() {
  const { id } = healthRoute.useParams();
  const { topic } = healthRoute.useSearch();
  const navigate = healthRoute.useNavigate();
  return (
    <Loaded query={useQuery(revisionQueries.health(id))}>
      {(health) => (
        <HealthView
          health={health}
          topic={topic}
          onTopic={(next) => navigate({ search: { topic: next }, replace: true })}
        />
      )}
    </Loaded>
  );
}

export function RevisionCost() {
  const { id } = costRoute.useParams();
  const search = costRoute.useSearch();
  const navigate = costRoute.useNavigate();
  const { data: revision } = useSuspenseQuery(revisionQueries.one(id));
  const found = useQuery({ ...priceQueries.board(id, search), placeholderData: keepPreviousData });
  return (
    <>
      <CostFilters search={search} onChange={(next) => navigate({ search: next, replace: true })} />
      <Loaded query={found}>
        {(answer) => (
          <PartsCostView cost={answer.cost}>
            <Purchases answer={answer} revision={revision} />
          </PartsCostView>
        )}
      </Loaded>
    </>
  );
}

export function RevisionFiles() {
  const { id } = filesRoute.useParams();
  const { data: revision } = useSuspenseQuery(revisionQueries.one(id));
  return (
    <Section
      title="Files"
      note="What the manufacturer of the PCB needs, such as Gerber files and placement data."
      tools={
        revision.can_edit && (
          <Dialog trigger={<IconButton icon={Plus} label="Add a file" />} title="Add a file">
            {(close) => <FileForm revision={revision} close={close} />}
          </Dialog>
        )
      }
    >
      <Files revision={revision} editable={revision.can_edit} />
    </Section>
  );
}

function FileForm({ revision, close }: { revision: PcbRevisionDetail; close: () => void }) {
  const form = useForm({
    initial: { kind: "fabrication" as PcbFileKind, file: null as File | null },
    send: async ({ kind, file }) => {
      if (!file) throw new Error("Choose a file first.");
      return read(
        api.POST("/api/v1/pcb-revisions/{revision_id}/files", {
          params: { path: { revision_id: revision.id } },
          body: { kind, file: asUpload(file) },
          bodySerializer: asForm,
        }),
      );
    },
    done: close,
  });
  return (
    <Form form={form} guard={false}>
      <SelectField {...form.field("kind")} label="Kind" options={optionsOf(pcbFileKinds)} />
      <FileField {...form.field("file")} label="File" hint="Up to 200 MB" />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          Add
        </Button>
        <Button onClick={close}>Cancel</Button>
      </Actions>
    </Form>
  );
}

export function RevisionChanges() {
  const { id } = changesRoute.useParams();
  const { base } = changesRoute.useSearch();
  const navigate = changesRoute.useNavigate();
  const found = useQuery({
    ...revisionQueries.comparison(id, base),
    placeholderData: keepPreviousData,
  });
  return (
    <Loaded query={found}>
      {({ changes, others }) => (
        <>
          {others.length > 0 && (
            <Filters>
              <FilterSelect
                label="Compare with"
                any={changes && !base ? `Revision ${changes.base.name}` : "The release before"}
                value={base}
                options={others.map((one) => [one.id, `Revision ${one.name}`])}
                onChange={(next) => navigate({ search: { base: next }, replace: true })}
              />
            </Filters>
          )}
          {changes ? (
            <Comparison changes={changes} />
          ) : (
            <p>
              {others.length > 0
                ? "Nothing was released before this revision. Choose another one to compare."
                : "This is the only revision, so there is nothing to compare."}
            </p>
          )}
        </>
      )}
    </Loaded>
  );
}

export function RevisionDownloads() {
  const { id } = downloadsRoute.useParams();
  const may = useMay();
  const found = useQuery(revisionQueries.downloads(id));
  const columns: (Column<BomDownloadRow> | false)[] = [
    { key: "name", header: "File", main: true, cell: (kept) => kept.name },
    { key: "at", header: "Date", cell: (kept) => <Moment at={kept.at} /> },
    { key: "by", header: "By", cell: (kept) => <Person person={kept.by} /> },
    may("product.download", "part.view") && {
      key: "actions",
      header: "Actions",
      actions: true,
      cell: (kept) => (
        <ExternalIcon
          icon={Download}
          href={`/api/v1/bom-downloads/${kept.id}`}
          download
          label={`Download ${kept.name}`}
          hint="Download the file as it was then"
        />
      ),
    },
  ];
  return (
    <Section
      title="Downloaded BOMs"
      note="Every BOM with MPNs that somebody downloaded, exactly as it was handed out."
    >
      <Loaded query={found}>
        {(kept) => (
          <Table
            label="Downloaded BOMs"
            columns={columns}
            rows={kept}
            rowKey={(one) => one.id}
            empty="Nobody has downloaded the BOM yet."
          />
        )}
      </Loaded>
    </Section>
  );
}
