/** Status words with their colours, the same on every page. */
import { Link } from "@tanstack/react-router";
import type { Lifecycle, MpnInfo, MpnStatus, Rohs, State } from "@/api";
import { formatDay } from "@/format";
import {
  lifecycles,
  lifecycleTones,
  mpnStatuses,
  mpnStatusTones,
  rohs,
  rohsTones,
  states,
  stateTones,
} from "@/labels";
import { Status } from "@/ui/Status";

export function StateStatus({ state, replaced = false }: { state: State; replaced?: boolean }) {
  if (replaced) return <Status tone="none">Replaced</Status>;
  return <Status tone={stateTones[state]}>{states[state]}</Status>;
}

/** Boards are released, not approved. */
export function ReleaseStatus({ state, replaced = false }: { state: State; replaced?: boolean }) {
  if (state === "approved" && !replaced) return <Status tone="good">Released</Status>;
  return <StateStatus state={state} replaced={replaced} />;
}

/** What needs an MPN has to wait until the MPN itself is approved. This leads to its review. */
export function MpnNotApproved({ mpn }: { mpn: MpnInfo }) {
  return (
    <Status tone={stateTones[mpn.state]}>
      <Link to="/reviews/$kind/$id" params={{ kind: "mpn", id: mpn.id }}>
        MPN {mpn.state === "draft" ? "is a draft" : "in review"}
      </Link>
    </Status>
  );
}

export function MpnStatusText({ status, until }: { status: MpnStatus; until: string | null }) {
  return (
    <Status tone={mpnStatusTones[status]}>
      {mpnStatuses[status]}
      {until && ` until ${formatDay(until)}`}
    </Status>
  );
}

export function RohsText({ value }: { value: Rohs }) {
  return <Status tone={rohsTones[value]}>{rohs[value]}</Status>;
}

export function LifecycleText({ value }: { value: Lifecycle }) {
  return <Status tone={lifecycleTones[value]}>{lifecycles[value]}</Status>;
}
