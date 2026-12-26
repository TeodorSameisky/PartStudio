import type { ReactNode } from "react";
import type { Move, PersonRef, State } from "@/api";
import { ButtonLink } from "@/ui/Button";
import { Muted } from "@/ui/Feedback";
import { Banner } from "@/ui/Page";
import { MoveText, WaitsFor } from "./Move";

/** What waits for an approval, and the way there. */
export function OpenWork({
  kind,
  name,
  work,
  children,
}: {
  kind: string;
  /** Such as "Revision 2". */
  name: string;
  work: {
    id: string;
    state: State;
    change_reason: string;
    pending: PersonRef[];
    move: Move | null;
  };
  children?: ReactNode;
}) {
  const { id, state, change_reason, pending, move } = work;
  const waiting = state === "in_review";
  return (
    <Banner
      tools={
        <ButtonLink to="/reviews/$kind/$id" params={{ kind, id }}>
          {waiting ? "Open review" : "Review and send"}
        </ButtonLink>
      }
    >
      <p>
        {name} is {waiting ? "in review" : "a draft"}
        {change_reason ? `: ${change_reason}` : "."}
      </p>
      {waiting ? (
        <Muted>
          <WaitsFor people={pending} />
        </Muted>
      ) : (
        move && (
          <Muted>
            <MoveText move={move} />
          </Muted>
        )
      )}
      {children}
    </Banner>
  );
}
