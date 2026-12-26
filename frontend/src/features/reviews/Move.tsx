import type { Move, PersonRef } from "@/api";
import { listed } from "@/format";
import { steps } from "@/labels";
import { Day } from "@/ui/Time";

/** How something got its state: "Returned for changes by Ben on 3 May 2026: Wrong package". */
export function MoveText({ move }: { move: Move }) {
  return (
    <>
      {steps[move.step]} by {move.by.name} on <Day at={move.at} />
      {move.text ? `: ${move.text}` : "."}
    </>
  );
}

/** Who gave something up, and why. Its page stays, because its name is still taken. */
export function Discarded({
  what,
  decision: { decided_by, decision_note },
}: {
  what: string;
  decision: { decided_by: PersonRef | null; decision_note: string };
}) {
  return (
    <p>
      {what} was discarded
      {decided_by && ` by ${decided_by.name}`}
      {decision_note ? `: ${decision_note}` : "."}
    </p>
  );
}

/** Who has to act before it goes on. */
export function WaitsFor({ people }: { people: PersonRef[] }) {
  if (people.length === 0) return "Waits for somebody who can approve it.";
  return `Waits for ${listed(people.map((one) => one.name))}.`;
}
