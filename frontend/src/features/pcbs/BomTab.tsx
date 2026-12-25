import { useMutation, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi } from "@tanstack/react-router";
import { Download, FileSpreadsheet, Upload } from "lucide-react";
import {
  api,
  asForm,
  asUpload,
  type Bom,
  type BomRow,
  type PcbRevisionDetail,
  queryClient,
  read,
} from "@/api";
import { useMay } from "@/app/session";
import { MpnLink, PartLink, ProductLink, Several, Sub } from "@/features/shared/Names";
import { MpnStatusText } from "@/features/shared/States";
import { count, formatNumber } from "@/format";
import { lineProblems } from "@/labels";
import { Actions, Button, ExternalIcon, IconButton } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { ErrorText, Loaded } from "@/ui/Feedback";
import { FileField } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";
import { Narrow } from "@/ui/Narrow";
import { notify } from "@/ui/Notices";
import { Fact, Facts, Section } from "@/ui/Page";
import { Status } from "@/ui/Status";
import { type Column, Table } from "@/ui/Table";
import styles from "./Bom.module.css";
import { revisionQueries } from "./queries";

const route = getRouteApi("/pcb-revisions/$id/");

export function BomTab() {
  const { id } = route.useParams();
  const { data: revision } = useSuspenseQuery(revisionQueries.one(id));
  const bom = useQuery(revisionQueries.bom(id));
  const upload = revision.can_edit && <UploadBom revision={revision} />;
  return (
    <>
      <RevisionFacts revision={revision} />
      <Section
        title="BOM"
        tools={
          <>
            {upload}
            {revision.bom_name && revision.can_download && (
              <ExternalIcon
                icon={FileSpreadsheet}
                href={`/api/v1/pcb-revisions/${id}/bom-file`}
                download
                label="Download the uploaded file"
              />
            )}
            {revision.can_download_bom && <DownloadBom id={id} />}
          </>
        }
        note={
          revision.bom_name && (
            <>
              {bom.data && `${count(bom.data.lines.length, "line")} from `}
              {revision.bom_name}.
              {revision.not_fitted > 0 &&
                ` ${count(revision.not_fitted, "row")} for parts that are not fitted were left out.`}
            </>
          )
        }
      >
        <Loaded query={bom}>{(data) => <Lines bom={data} />}</Loaded>
      </Section>
    </>
  );
}

function RevisionFacts({ revision }: { revision: PcbRevisionDetail }) {
  const { notes, repository_ref, products } = revision;
  if (!notes && !repository_ref && products.length === 0) return null;
  return (
    <div className={styles.facts}>
      <Facts>
        {notes && <Fact name="What is new">{notes}</Fact>}
        {repository_ref && <Fact name="Tag or commit">{repository_ref}</Fact>}
        {products.length > 0 && (
          <Fact name="Used in">
            <Several items={products} itemKey={(product) => product.id}>
              {(product) => (
                <>
                  <ProductLink product={product} /> × {product.quantity}
                </>
              )}
            </Several>
          </Fact>
        )}
      </Facts>
    </div>
  );
}

function Lines({ bom }: { bom: Bom }) {
  const { problem } = route.useSearch();
  const navigate = route.useNavigate();
  const may = useMay();
  const lines = problem ? bom.lines.filter((line) => line.problem === problem) : bom.lines;
  return (
    <>
      {bom.problems.length > 0 && (
        <Narrow
          label="Only lines with this problem"
          all={bom.lines.length}
          value={problem}
          choices={bom.problems.map((one) => ({
            value: one.problem,
            text: lineProblems[one.problem],
            number: one.lines,
          }))}
          onChange={(next) => navigate({ search: { problem: next }, replace: true })}
        />
      )}
      <Table
        long
        label="BOM"
        columns={columnsFor(may("part.view"))}
        rows={lines}
        rowKey={(line) => `${line.kpn} ${line.description} ${line.references}`}
        empty={problem ? "No line has this problem." : "No BOM yet."}
      />
    </>
  );
}

function columnsFor(withParts: boolean): (Column<BomRow> | false)[] {
  return [
    {
      key: "kpn",
      header: "Part number",
      main: true,
      tight: true,
      cell: (line) => <PartLink kpn={line.kpn} known={line.known && withParts} />,
    },
    { key: "description", header: "Description", cell: (line) => line.description },
    {
      key: "quantity",
      header: "Quantity",
      numeric: true,
      cell: (line) => formatNumber(line.quantity),
    },
    {
      key: "references",
      header: "References",
      cell: (line) => <span className={styles.references}>{line.references}</span>,
    },
    withParts && { key: "mpns", header: "Approved MPNs", cell: (line) => <Mpns line={line} /> },
    { key: "status", header: "Status", cell: (line) => <LineStatus line={line} /> },
  ];
}

function Mpns({ line }: { line: BomRow }) {
  return (
    <ul>
      {line.mpns.map(({ mpn, restriction }) => (
        <li key={mpn.id}>
          <MpnLink mpn={mpn} /> {mpn.manufacturer}
          {mpn.status !== "active" && (
            <Sub>
              {mpn.status === "unknown" ? (
                <Status tone="none">Status unknown</Status>
              ) : (
                <MpnStatusText status={mpn.status} until={mpn.last_buy_date} />
              )}
            </Sub>
          )}
          {restriction && <Sub>{restriction}</Sub>}
        </li>
      ))}
    </ul>
  );
}

function LineStatus({ line }: { line: BomRow }) {
  if (!line.problem) return <Status tone="good">OK</Status>;
  return (
    <>
      <Status tone="bad">{lineProblems[line.problem]}</Status>
      {line.replaced_by && (
        <Sub>
          Replaced by <PartLink kpn={line.replaced_by} />
        </Sub>
      )}
    </>
  );
}

function UploadBom({ revision }: { revision: PcbRevisionDetail }) {
  const label = revision.bom_name ? "Replace the BOM" : "Upload the BOM";
  return (
    <Dialog trigger={<IconButton icon={Upload} label={label} />} title={label}>
      {(close) => <UploadForm revision={revision} close={close} />}
    </Dialog>
  );
}

function UploadForm({ revision, close }: { revision: PcbRevisionDetail; close: () => void }) {
  const form = useForm({
    initial: { file: null as File | null },
    send: async ({ file }) => {
      if (!file) throw new Error("Choose a file first.");
      return read(
        api.POST("/api/v1/pcb-revisions/{revision_id}/bom", {
          params: { path: { revision_id: revision.id } },
          body: { version: revision.version, file: asUpload(file) },
          bodySerializer: asForm,
        }),
      );
    },
    done: close,
  });
  return (
    <Form form={form} guard={false}>
      <FileField
        {...form.field("file")}
        label="BOM"
        hint="A CSV file with a column for the part number (KPN) and one for the references or the quantity. A file with problems changes nothing."
        accept=".csv,.txt,.tsv"
      />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          Upload
        </Button>
        <Button onClick={close}>Cancel</Button>
      </Actions>
    </Form>
  );
}

/** Makes the BOM with the MPNs approved now. PartStudio keeps a copy of what was handed out. */
function DownloadBom({ id }: { id: string }) {
  const { mutate, isPending, error } = useMutation({
    mutationFn: () =>
      read(
        api.POST("/api/v1/pcb-revisions/{revision_id}/bom-downloads", {
          params: { path: { revision_id: id } },
        }),
      ),
    onSuccess: async (made) => {
      notify(`${made.name} is kept under Downloads.`);
      await queryClient.invalidateQueries({ queryKey: ["pcb-revisions", id, "downloads"] });
      window.location.assign(`/api/v1/bom-downloads/${made.id}`);
    },
  });
  return (
    <>
      <ErrorText error={error} />
      <Button busy={isPending} onClick={() => mutate()}>
        <Download size={14} aria-hidden /> BOM with MPNs
      </Button>
    </>
  );
}
