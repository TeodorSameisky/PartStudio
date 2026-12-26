import { useSuspenseQuery } from "@tanstack/react-query";
import type { ReviewPanel } from "@/api";
import { partQueries } from "@/features/parts/queries";
import { PartLink } from "@/features/shared/Names";
import { MpnNotApproved } from "@/features/shared/States";
import { Section } from "@/ui/Page";
import { UsedMpns } from "./PartReview";

/** Whether one more MPN may be mounted for a part. The MPN itself is approved on its own. */
export function MpnUseReview({ panel }: { panel: ReviewPanel }) {
  const { data } = useSuspenseQuery(partQueries.use(panel.id));
  const { mpn } = data.use;
  return (
    <>
      <Section title="Part">
        <p>
          <PartLink kpn={data.kpn} /> {data.description}
        </p>
      </Section>
      <Section title="MPN" note={mpn.state !== "approved" && <MpnNotApproved mpn={mpn} />}>
        <UsedMpns uses={[data.use]} />
      </Section>
      <Section title="Other MPNs of this part">
        <UsedMpns uses={data.others} empty="It would be the only one." />
      </Section>
    </>
  );
}
