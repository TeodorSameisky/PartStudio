import type { BomHealth, HealthRow, HealthSummary, HealthTopic } from "@/api";
import { BomPart, lineKey, MpnLink, Several } from "@/features/shared/Names";
import { count } from "@/format";
import { healthTopics } from "@/labels";
import { Muted } from "@/ui/Feedback";
import { Narrow } from "@/ui/Narrow";
import { Section } from "@/ui/Page";
import { Status } from "@/ui/Status";
import { type Column, Table } from "@/ui/Table";

const summaries: Column<HealthSummary>[] = [
  { key: "topic", header: "Check", main: true, cell: (one) => healthTopics[one.topic] },
  { key: "result", header: "Result", cell: (one) => <Result summary={one} /> },
  {
    key: "unknown",
    header: "Not checked",
    cell: (one) => one.unknown > 0 && `${count(one.unknown, "part")} without an approved MPN`,
  },
];

function Result({ summary: { problems, warnings, unknown } }: { summary: HealthSummary }) {
  if (problems + warnings === 0) {
    return unknown > 0 ? (
      <Status tone="none">Nothing found</Status>
    ) : (
      <Status tone="good">OK</Status>
    );
  }
  const words = [
    problems > 0 && count(problems, "problem"),
    warnings > 0 && count(warnings, "warning"),
  ];
  return <Status tone={problems > 0 ? "bad" : "wait"}>{words.filter(Boolean).join(", ")}</Status>;
}

/** What could stop a board or product from being built, part by part. */
export function HealthView({
  health,
  topic,
  onTopic,
}: {
  health: BomHealth;
  topic: HealthTopic | undefined;
  onTopic: (topic: HealthTopic | undefined) => void;
}) {
  const { parts, lines } = health;
  if (parts === 0) return <p>There is no BOM to check yet.</p>;
  if (lines.length === 0) {
    return <Status tone="good">{`No problems found in ${count(parts, "part")}.`}</Status>;
  }
  const touches = (line: HealthRow, one: HealthTopic) =>
    line.problems.some((problem) => problem.topic === one);
  const topics = health.summaries
    .map(({ topic: one }) => ({
      value: one,
      text: healthTopics[one],
      number: lines.filter((line) => touches(line, one)).length,
    }))
    .filter((one) => one.number > 0);

  const columns: Column<HealthRow>[] = [
    {
      key: "part",
      header: "Part number",
      main: true,
      cell: (line) => <BomPart line={line} />,
    },
    {
      key: "mpns",
      header: "Approved MPNs",
      cell: (line) => (
        <Several items={line.mpns} itemKey={(mpn) => mpn.id} none={<Muted>None</Muted>}>
          {(mpn) => (
            <>
              <MpnLink mpn={mpn} /> {mpn.manufacturer}
            </>
          )}
        </Several>
      ),
    },
    {
      key: "problems",
      header: "What is wrong",
      cell: (line) => (
        <ul>
          {line.problems
            .filter((problem) => !topic || problem.topic === topic)
            .map((problem) => (
              <li key={problem.topic}>
                <Status tone={problem.level === "problem" ? "bad" : "wait"}>{problem.text}</Status>
              </li>
            ))}
        </ul>
      ),
    },
  ];

  return (
    <>
      <Section title={`${lines.length} of ${count(parts, "part")} need attention`}>
        <Table
          label="Checks"
          columns={summaries}
          rows={health.summaries}
          rowKey={(one) => one.topic}
        />
      </Section>
      <Section title="Parts">
        <Narrow
          label="Only parts with this problem"
          all={lines.length}
          value={topic}
          choices={topics}
          onChange={onTopic}
        />
        <Table
          label="Parts that need attention"
          columns={columns}
          rows={topic ? lines.filter((line) => touches(line, topic)) : lines}
          rowKey={lineKey}
          empty="No part has this problem."
        />
      </Section>
    </>
  );
}
