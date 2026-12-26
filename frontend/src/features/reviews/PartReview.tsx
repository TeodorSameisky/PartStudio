import { useSuspenseQuery } from "@tanstack/react-query";
import type { ReviewPanel, UsedMpn, ValueChange } from "@/api";
import { partQueries } from "@/features/parts/queries";
import { MpnName } from "@/features/shared/Names";
import { MpnNotApproved, MpnStatusText, RohsText } from "@/features/shared/States";
import { count } from "@/format";
import { Muted } from "@/ui/Feedback";
import { Section } from "@/ui/Page";
import { Status } from "@/ui/Status";
import { type Column, Table } from "@/ui/Table";
import { CadReview } from "./CadReview";
import styles from "./Review.module.css";

const name: Column<ValueChange> = {
  key: "name",
  header: "Name",
  main: true,
  cell: (row) => row.name,
};

const values: Column<ValueChange>[] = [
  name,
  { key: "value", header: "Value", cell: (row) => <Value text={row.after} /> },
];

const differences: Column<ValueChange>[] = [
  name,
  { key: "before", header: "Before", cell: (row) => <Value text={row.before} /> },
  { key: "after", header: "After", cell: (row) => <Value text={row.after} /> },
];

function Value({ text }: { text: string }) {
  return text ? <span style={{ whiteSpace: "pre-line" }}>{text}</span> : <Muted>Not set</Muted>;
}

/** The content of a revision, compared with the one that is approved now. */
export function PartReview({ panel }: { panel: ReviewPanel }) {
  const { data: revision } = useSuspenseQuery(partQueries.revision(panel.id));
  const changed = revision.changes.filter((row) => row.changed);
  const same = revision.changes.filter((row) => !row.changed);
  const compared = revision.compared_with !== null;
  const { new_mpns, mpns_in_use } = revision;
  const drafts = panel.state === "draft" && new_mpns.some(({ mpn }) => mpn.state === "draft");
  const one = mpns_in_use.length === 1;
  const stay =
    compared &&
    changed.length > 0 &&
    mpns_in_use.length > 0 &&
    `${count(mpns_in_use.length, "MPN")} already in use ${one ? "stays" : "stay"} approved. ` +
      `Check that ${one ? "it still fits" : "they still fit"}.`;

  return (
    <>
      {revision.change_reason && (
        <Section title="Why">
          <p>{revision.change_reason}</p>
        </Section>
      )}
      {compared ? (
        <Section title={`Compared with revision ${revision.compared_with}`}>
          <Table
            label="Changes"
            columns={differences}
            rows={changed}
            rowKey={(row) => row.name}
            empty="Nothing is different."
          />
          {same.length > 0 && (
            <details className={styles.unchanged}>
              <summary>{same.length} unchanged</summary>
              <Table label="Unchanged" columns={values} rows={same} rowKey={(row) => row.name} />
            </details>
          )}
        </Section>
      ) : (
        <Section
          title="Content"
          note={
            revision.number_is_final
              ? "This is the first revision of a new part."
              : `This is the first revision of a new part. Its number ${revision.kpn} was entered by hand. The approval makes it final.`
          }
        >
          <Table
            label="Content"
            columns={values}
            rows={revision.changes}
            rowKey={(row) => row.name}
          />
        </Section>
      )}
      <Section
        title="MPNs"
        note={drafts ? "MPNs that are drafts are sent for approval with the part." : stay}
      >
        <UsedMpns
          uses={[...new_mpns, ...mpns_in_use]}
          approval={(use) => {
            if (use.mpn.state !== "approved") return <MpnNotApproved mpn={use.mpn} />;
            return new_mpns.includes(use) ? (
              <Status tone="wait">New</Status>
            ) : (
              <Status tone="good">In use</Status>
            );
          }}
        />
      </Section>
      {panel.along
        .filter(({ kind }) => kind === "cad_revision")
        .map((cad) => (
          <CadReview key={cad.id} panel={cad} />
        ))}
    </>
  );
}

export function UsedMpns({
  uses,
  approval,
  empty = "This part has no MPN yet.",
}: {
  uses: UsedMpn[];
  approval?: (use: UsedMpn) => React.ReactNode;
  empty?: string;
}) {
  const columns: (Column<UsedMpn> | false)[] = [
    {
      key: "mpn",
      header: "MPN",
      main: true,
      cell: ({ mpn, restriction }) => <MpnName mpn={mpn} restriction={restriction} />,
    },
    { key: "maker", header: "Manufacturer", cell: ({ mpn }) => mpn.manufacturer },
    { key: "description", header: "Description", cell: ({ mpn }) => mpn.description },
    {
      key: "status",
      header: "Status",
      cell: ({ mpn }) => <MpnStatusText status={mpn.status} until={mpn.last_buy_date} />,
    },
    { key: "rohs", header: "RoHS", cell: ({ mpn }) => <RohsText value={mpn.rohs} /> },
    approval !== undefined && { key: "approval", header: "Approval", cell: approval },
  ];
  return (
    <Table label="MPNs" columns={columns} rows={uses} rowKey={(use) => use.id} empty={empty} />
  );
}
