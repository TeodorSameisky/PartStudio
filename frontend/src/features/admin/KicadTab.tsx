import { useSuspenseQuery } from "@tanstack/react-query";
import type { Computer, PanelSignIn } from "@/api";
import {
  DisconnectComputer,
  DisconnectPanel,
  PackageFacts,
  programColumn,
  usedColumn,
} from "@/features/shared/Computers";
import { Muted } from "@/ui/Feedback";
import { Fact, Facts, Section } from "@/ui/Page";
import { Person } from "@/ui/People";
import { type Column, Table } from "@/ui/Table";
import { JobsTable } from "./JobsTab";
import { adminQueries } from "./queries";

const personColumn: Column<Computer | PanelSignIn> = {
  key: "person",
  header: "Person",
  main: true,
  cell: ({ person }) => <Person person={person} />,
};

const computerColumns: Column<Computer>[] = [
  personColumn,
  { key: "name", header: "Computer", cell: (computer) => computer.name },
  usedColumn,
  programColumn,
  {
    key: "actions",
    header: "Actions",
    actions: true,
    cell: (computer) => <DisconnectComputer computer={computer} of={computer.person.name} />,
  },
];

const panelColumns: Column<PanelSignIn>[] = [
  personColumn,
  usedColumn,
  {
    key: "actions",
    header: "Actions",
    actions: true,
    cell: (panel) => <DisconnectPanel panel={panel} of={panel.person.name} />,
  },
];

/** Is the library published, and who uses it? */
export function KicadTab() {
  const { data } = useSuspenseQuery({ ...adminQueries.kicad(), refetchInterval: 10_000 });
  return (
    <>
      <Section
        title="Library"
        note="After every approval, the worker builds a new package for KiCad and writes a copy into the Git repository. Parts and their values need no job, because KiCad asks for them directly."
      >
        <Facts>
          <PackageFacts made={data.package} />
          <Fact name="Git repository">
            {data.git ? (
              `${data.git.address}, branch ${data.git.branch}`
            ) : (
              <Muted>None is set up on this server.</Muted>
            )}
          </Fact>
        </Facts>
        <JobsTable jobs={data.jobs} running={data.worker_running} />
      </Section>
      <Section title="Computers">
        <Table
          label="Computers"
          columns={computerColumns}
          rows={data.computers}
          rowKey={(computer) => computer.id}
          empty="Nobody has connected a computer."
        />
      </Section>
      <Section title="Remote Symbols panel">
        <Table
          label="Remote Symbols panel"
          columns={panelColumns}
          rows={data.panels}
          rowKey={(panel) => panel.id}
          empty="Nobody uses it."
        />
      </Section>
    </>
  );
}
