import type { BomLineChange, PcbChanges, PcbFileChange } from "@/api";
import { PartLink, Sub } from "@/features/shared/Names";
import { count, formatNumber } from "@/format";
import { pcbFileKinds } from "@/labels";
import { Muted } from "@/ui/Feedback";
import { Section } from "@/ui/Page";
import { Status } from "@/ui/Status";
import { type Column, Table } from "@/ui/Table";
import type { Tone } from "@/ui/tone";

const part: Column<BomLineChange> = {
  key: "part",
  header: "Part number",
  main: true,
  cell: (row) => (
    <>
      <PartLink kpn={row.kpn} known={row.known} />
      <Sub>{row.description}</Sub>
    </>
  ),
};

const groups: [key: "added" | "changed" | "deleted", title: string, tone: Tone][] = [
  ["added", "Added", "good"],
  ["changed", "Changed", "wait"],
  ["deleted", "Deleted", "bad"],
];

function columnsFor(group: "added" | "changed" | "deleted"): Column<BomLineChange>[] {
  if (group !== "changed") {
    return [
      part,
      {
        key: "quantity",
        header: "Quantity",
        numeric: true,
        cell: (row) => formatNumber(row.after ?? row.before ?? ""),
      },
      { key: "references", header: "References", cell: (row) => row.references.join(", ") },
    ];
  }
  return [
    part,
    {
      key: "quantity",
      header: "Quantity",
      numeric: true,
      cell: ({ before, after }) =>
        before === after
          ? formatNumber(after ?? "")
          : `${formatNumber(before ?? "0")} → ${formatNumber(after ?? "0")}`,
    },
    {
      key: "references",
      header: "References",
      cell: (row) => (
        <>
          {row.new_references.length > 0 && <div>Added: {row.new_references.join(", ")}</div>}
          {row.old_references.length > 0 && <div>Deleted: {row.old_references.join(", ")}</div>}
          {row.new_references.length + row.old_references.length === 0 && <Muted>No change</Muted>}
        </>
      ),
    },
  ];
}

const files: Column<PcbFileChange>[] = [
  { key: "kind", header: "File", main: true, cell: (file) => pcbFileKinds[file.kind] },
  { key: "before", header: "Before", cell: (file) => file.before ?? <Muted>None</Muted> },
  {
    key: "after",
    header: "After",
    cell: (file) => (
      <>
        {file.after ?? <Muted>Deleted</Muted>}
        {file.same_name && <Sub>Same name, other content</Sub>}
      </>
    ),
  },
];

/** What differs between two revisions of a PCB: the lines of the BOM and the files. */
export function Comparison({ changes }: { changes: PcbChanges }) {
  const numbers = groups
    .filter(([key]) => changes[key].length > 0)
    .map(([key]) => `${changes[key].length} ${key}`);
  const same = changes.unchanged_files;
  return (
    <>
      <Section
        title="BOM"
        note={`Compared with revision ${changes.base.name}: ${[...numbers, `${changes.unchanged} unchanged`].join(", ")}.`}
      >
        {groups.map(
          ([key, title, tone]) =>
            changes[key].length > 0 && (
              <div key={key} style={{ marginBlockStart: "1rem" }}>
                <h3>
                  <Status tone={tone}>{title}</Status>
                </h3>
                <Table
                  label={title}
                  columns={columnsFor(key)}
                  rows={changes[key]}
                  rowKey={(row) => row.kpn}
                />
              </div>
            ),
        )}
      </Section>
      <Section title="Files" note={same > 0 ? `${count(same, "file")} unchanged.` : undefined}>
        {changes.files.length + same === 0 && <Muted>Neither revision has files.</Muted>}
        {changes.files.length > 0 && (
          <Table
            label="Files"
            columns={files}
            rows={changes.files}
            rowKey={(file) => `${file.kind} ${file.before} ${file.after}`}
          />
        )}
      </Section>
    </>
  );
}
