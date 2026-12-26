import { useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link } from "@tanstack/react-router";
import type { ComponentType } from "react";
import type { ReviewPanel } from "@/api";
import { ReleaseStatus, StateStatus } from "@/features/shared/States";
import { listed } from "@/format";
import { ButtonLink } from "@/ui/Button";
import { Muted } from "@/ui/Feedback";
import { Banner, Columns, Page } from "@/ui/Page";
import { Day } from "@/ui/Time";
import { CadReview } from "./CadReview";
import { Conversation } from "./Conversation";
import { Decision } from "./Decision";
import { MpnReview } from "./MpnReview";
import { MpnUseReview } from "./MpnUseReview";
import { PartReview } from "./PartReview";
import { PcbReview } from "./PcbReview";
import { reviewQueries } from "./queries";

const route = getRouteApi("/reviews/$kind/$id");

/** What there is to see before somebody decides, and what the page behind it is called. */
const kinds: Record<string, { Content: ComponentType<{ panel: ReviewPanel }>; item: string }> = {
  mpn: { Content: MpnReview, item: "MPN" },
  part_revision: { Content: PartReview, item: "part" },
  mpn_use: { Content: MpnUseReview, item: "part" },
  pcb_revision: { Content: PcbReview, item: "PCB" },
  cad_revision: { Content: CadReview, item: "part" },
};

/** The one page where everything is approved: what changes on the left, the decision beside it. */
export function ReviewPage() {
  const { kind, id } = route.useParams();
  const { data: panel } = useSuspenseQuery(reviewQueries.panel(kind, id));
  const { Content, item } = kinds[kind] ?? {};
  // CAD data can also be for the library alone.
  const behind = panel.item === "/library" ? "CAD data" : (item ?? "it");
  return (
    <Page
      title={panel.name}
      tab={`Review ${panel.name}`}
      lead={panel.about}
      trail={[
        <Link key="reviews" to="/reviews">
          Reviews
        </Link>,
      ]}
      meta={
        <>
          {kind === "pcb_revision" ? (
            <ReleaseStatus state={panel.state} />
          ) : (
            <StateStatus state={panel.state} />
          )}
          <Muted>
            {panel.submitted_at ? (
              <>
                Sent by {panel.created_by.name} on <Day at={panel.submitted_at} />
              </>
            ) : (
              <>Made by {panel.created_by.name}</>
            )}
            {panel.ai_clients.length > 0 && <>, prepared with {listed(panel.ai_clients)}</>}
          </Muted>
        </>
      }
      tools={<ButtonLink to={panel.item}>Open {behind}</ButtonLink>}
    >
      {panel.decided_with && (
        <Banner tools={<ButtonLink to={panel.decided_with.link}>Open that review</ButtonLink>}>
          This is decided together with {panel.decided_with.name}.
        </Banner>
      )}
      <Columns
        decision={
          <>
            <Decision key={panel.version} panel={panel} />
            <Conversation panel={panel} />
          </>
        }
      >
        {Content ? <Content panel={panel} /> : null}
      </Columns>
    </Page>
  );
}
