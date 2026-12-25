import { Link } from "@tanstack/react-router";
import type { MpnDetail, StatusCheck } from "@/api";
import { MpnStatusText, RohsText } from "@/features/shared/States";
import { Muted } from "@/ui/Feedback";
import { Fact, Facts } from "@/ui/Page";
import { Day } from "@/ui/Time";

/** What is known about an MPN, the same on its page and in its review. */
export function MpnFacts({ mpn }: { mpn: MpnDetail }) {
  return (
    <Facts>
      <Fact name="Manufacturer">
        <Link to="/manufacturers/$id" params={{ id: mpn.manufacturer_id }}>
          {mpn.manufacturer}
        </Link>
      </Fact>
      <Fact name="Status">
        <MpnStatusText status={mpn.status} until={mpn.last_buy_date} />
        <LastCheck check={mpn.last_check} due={mpn.check_due} />
      </Fact>
      <Fact name="RoHS">
        <RohsText value={mpn.rohs} />
      </Fact>
      <Fact name="Datasheet">
        {mpn.datasheet_url ? (
          <a href={mpn.datasheet_url} target="_blank" rel="noreferrer">
            {hostOf(mpn.datasheet_url)}
          </a>
        ) : (
          <Muted>Not set</Muted>
        )}
      </Fact>
      {mpn.custom_made && <Fact name="Made">To our specification</Fact>}
      {mpn.notes && (
        <Fact name="Notes">
          <span style={{ whiteSpace: "pre-line" }}>{mpn.notes}</span>
        </Fact>
      )}
    </Facts>
  );
}

/** When somebody last looked whether it can still be bought, and where. */
function LastCheck({ check, due }: { check: StatusCheck | null; due: boolean }) {
  if (!check) {
    return (
      <div>
        <Muted>Never checked</Muted>
      </div>
    );
  }
  return (
    <div>
      <Muted>
        Checked on <Day at={check.at} /> by {check.by.name}
        {check.source && `: ${check.source}`}
        {due && ". Please check it again."}
      </Muted>
    </div>
  );
}

function hostOf(address: string): string {
  return URL.parse(address)?.hostname ?? address;
}
