import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import type { ReviewPanel } from "@/api";
import { Comparison } from "@/features/pcbs/Comparison";
import { Files } from "@/features/pcbs/Files";
import { Problems } from "@/features/pcbs/Problems";
import { revisionQueries } from "@/features/pcbs/queries";
import { count } from "@/format";
import { ButtonLink } from "@/ui/Button";
import { Loaded } from "@/ui/Feedback";
import { Section } from "@/ui/Page";

/** A board before its release: what is wrong on the BOM, and what changed since the last one. */
export function PcbReview({ panel }: { panel: ReviewPanel }) {
  const { data: revision } = useSuspenseQuery(revisionQueries.one(panel.id));
  const bom = useQuery(revisionQueries.bom(panel.id));
  const comparison = useQuery(revisionQueries.comparison(panel.id));
  const open = panel.state === "draft" || panel.state === "in_review";

  return (
    <>
      {revision.notes && (
        <Section title="What is new">
          <p style={{ whiteSpace: "pre-line" }}>{revision.notes}</p>
        </Section>
      )}
      {open && (
        <Loaded query={bom}>
          {({ problems }) =>
            problems.length > 0 && (
              <Section title="Problems on the BOM">
                <Problems id={panel.id} problems={problems} />
              </Section>
            )
          }
        </Loaded>
      )}
      <Loaded query={comparison}>
        {({ changes }) =>
          changes ? (
            <Comparison changes={changes} />
          ) : (
            <Section
              title="Content"
              tools={
                <ButtonLink to="/pcb-revisions/$id" params={{ id: panel.id }}>
                  Open the BOM
                </ButtonLink>
              }
            >
              <p>
                This is the first revision of this PCB
                {bom.data && `, with ${count(bom.data.lines.length, "BOM line")}`}.
              </p>
              <Files revision={revision} />
            </Section>
          )
        }
      </Loaded>
    </>
  );
}
