import { useSuspenseQuery } from "@tanstack/react-query";
import type { PartOfMpn, ReviewPanel } from "@/api";
import { MpnFacts } from "@/features/mpns/MpnFacts";
import { mpnQueries } from "@/features/mpns/queries";
import { isSentWithPart, UseState } from "@/features/parts/PartMpns";
import { PartLink } from "@/features/shared/Names";
import { Section } from "@/ui/Page";
import { type Column, Table } from "@/ui/Table";

const columns: Column<PartOfMpn>[] = [
  {
    key: "kpn",
    header: "Part number",
    main: true,
    tight: true,
    cell: (use) => <PartLink kpn={use.kpn} />,
  },
  { key: "description", header: "Description", cell: (use) => use.description },
  { key: "restriction", header: "Only allowed for", cell: (use) => use.restriction },
  { key: "state", header: "Approval", cell: (use) => <UseState use={use} /> },
];

export function MpnReview({ panel }: { panel: ReviewPanel }) {
  const { data: mpn } = useSuspenseQuery(mpnQueries.one(panel.id));
  return (
    <>
      <Section title="Content" note={mpn.description}>
        <MpnFacts mpn={mpn} />
      </Section>
      {mpn.parts.length > 0 && (
        <Section
          title="Parts"
          note={isSentWithPart(mpn) && "The MPN is sent for approval with its part."}
        >
          <Table label="Parts" columns={columns} rows={mpn.parts} rowKey={(use) => use.id} />
        </Section>
      )}
    </>
  );
}
