import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { Plus, X } from "lucide-react";
import { useDeferredValue, useState } from "react";
import {
  api,
  type MpnDetail,
  type MpnInfo,
  type MpnSuggestions,
  type PartDetail,
  read,
  type UsedMpn,
} from "@/api";
import { sendStep } from "@/features/reviews/steps";
import { MpnName, Sub } from "@/features/shared/Names";
import { MpnNotApproved, MpnStatusText, RohsText, StateStatus } from "@/features/shared/States";
import { states } from "@/labels";
import { ActionDialog } from "@/ui/ActionDialog";
import { Actions, Button, IconButton } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { Loaded } from "@/ui/Feedback";
import { type Bound, TextField } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";
import { notify } from "@/ui/Notices";
import { Section } from "@/ui/Page";
import { Suggest } from "@/ui/Suggest";
import { type Column, Table } from "@/ui/Table";
import { Day } from "@/ui/Time";
import { partQueries } from "./queries";

/** The MPNs that may be mounted for this part. */
export function PartMpns({ part }: { part: PartDetail }) {
  const found = useQuery(partQueries.mpns(part.kpn));
  return (
    <Section title="MPNs" tools={part.can_propose && <ProposeMpn part={part} />}>
      <Loaded query={found}>
        {(uses) => (
          <Table
            label="MPNs"
            columns={mpnColumns(part)}
            rows={uses}
            rowKey={(use) => use.id}
            empty="This part has no MPN yet."
          />
        )}
      </Loaded>
    </Section>
  );
}

function mpnColumns(part: PartDetail): Column<UsedMpn>[] {
  return [
    {
      key: "mpn",
      header: "MPN",
      main: true,
      cell: ({ mpn, restriction }) => <MpnName mpn={mpn} restriction={restriction} />,
    },
    { key: "maker", header: "Manufacturer", cell: ({ mpn }) => mpn.manufacturer },
    {
      key: "status",
      header: "Status",
      cell: ({ mpn }) => <MpnStatusText status={mpn.status} until={mpn.last_buy_date} />,
    },
    { key: "rohs", header: "RoHS", cell: ({ mpn }) => <RohsText value={mpn.rohs} /> },
    {
      key: "state",
      header: "Approval",
      cell: (use) =>
        use.mpn.state === "approved" ? <UseState use={use} /> : <MpnNotApproved mpn={use.mpn} />,
    },
    {
      key: "actions",
      header: "Actions",
      actions: true,
      cell: (use) => <RemoveUse use={use} name={part.kpn} />,
    },
  ];
}

/** Whether the part may use the MPN. What was proposed for a new part is sent with that part. */
export function UseState({ use }: { use: UsedMpn }) {
  const { review, decided_at, decided_by } = use;
  return (
    <>
      <StateStatus state={review?.state ?? use.state} />
      {review?.state === "in_review" && (
        <Sub>
          <Link to={review.link}>Open review</Link>
        </Sub>
      )}
      {!review && decided_at && decided_by && (
        <Sub>
          <Day at={decided_at} /> by {decided_by.name}
        </Sub>
      )}
    </>
  );
}

/** Takes back a proposal, or ends the approval of an MPN that is in use. */
export function RemoveUse({ use, name }: { use: UsedMpn; name: string }) {
  if (!use.removal) return null;
  const approved = use.removal === "revoke";
  const mpn = `${use.mpn.manufacturer} ${use.mpn.mpn}`;
  const action = use.removal;
  return (
    <ActionDialog
      trigger={<IconButton icon={X} label={`Remove ${mpn} for ${name}`} hint="Remove this MPN" />}
      title={`Remove ${mpn}?`}
      text={approved ? `It may no longer be used for ${name}.` : "The proposal is taken back."}
      button="Remove"
      bad
      reason={approved && {}}
      send={(text) =>
        sendStep({ kind: "mpn_use", id: use.id, version: use.version }, action, { text })
      }
    />
  );
}

function ProposeMpn({ part }: { part: PartDetail }) {
  return (
    <Dialog
      trigger={<IconButton icon={Plus} label="Add an MPN" />}
      title={`Add an MPN for ${part.kpn}`}
    >
      {(close) => <ProposeForm part={part} close={close} />}
    </Dialog>
  );
}

function ProposeForm({ part, close }: { part: PartDetail; close: () => void }) {
  const { kpn, open_revision } = part;
  const [picked, setPicked] = useState<MpnInfo>();
  const form = useForm({
    initial: { mpn: "", restriction: "", reason: "" },
    send: (values) => {
      const mpn_id = picked?.mpn === values.mpn ? picked.id : null;
      const body = { ...values, mpn_id };
      return read(api.POST("/api/v1/parts/{kpn}/mpns", { params: { path: { kpn } }, body }));
    },
    done: (uses) => {
      const together = uses.some((use) => use.review?.kind === "part_revision");
      notify(
        together && open_revision
          ? `It is approved together with revision ${open_revision.number}.`
          : "It waits for approval.",
      );
      close();
    },
  });
  const typed = useDeferredValue(form.values.mpn.trim());
  const { data } = useQuery({
    ...partQueries.mpnSuggestions(kpn, typed),
    enabled: typed.length > 0,
  });

  return (
    <Form form={form} guard={false}>
      <Suggest
        {...form.field("mpn")}
        label="MPN"
        autoFocus
        items={data?.items ?? []}
        itemKey={(item) => item.id}
        itemText={(item) => item.mpn}
        show={(item) => (
          <>
            {item.mpn}
            {item.state !== "approved" && ` (${states[item.state].toLowerCase()})`}
            <Sub>
              {item.manufacturer}
              {item.description && `, ${item.description}`}
            </Sub>
          </>
        )}
        onPick={(item) => setPicked(item)}
      />
      {typed && data && data.items.length === 0 && (
        <NoSuggestion kpn={kpn} typed={typed} found={data} />
      )}
      {picked && picked.mpn === form.values.mpn && <NotApproved mpn={picked} part={part} />}
      <RestrictionField field={form.field("restriction")} />
      <TextField {...form.field("reason")} label="Reason" optional />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          Add
        </Button>
        <Button onClick={close}>Cancel</Button>
      </Actions>
    </Form>
  );
}

/** Whether a proposal is sent for approval at once. Otherwise it is sent with its part. */
export function waitsAtOnce(part: PartDetail): boolean {
  return part.approved || part.open_revision?.state === "in_review";
}

/** Whether nobody has to send this draft, because it was proposed for a part that is one too. */
export function isSentWithPart({ state, parts }: MpnDetail): boolean {
  return state === "draft" && parts.some(({ review }) => review?.state === "draft");
}

export function RestrictionField({ field }: { field: Bound<string> }) {
  return (
    <TextField
      {...field}
      label="Only allowed for"
      hint="For example a revision of the board or a maximum temperature."
      optional
    />
  );
}

/** What happens with an MPN that is not approved yet. */
function NotApproved({ mpn, part }: { mpn: MpnInfo; part: PartDetail }) {
  if (mpn.state === "approved") return null;
  if (mpn.state === "in_review") {
    return <p>This MPN is in review. It has to be approved before the part can use it.</p>;
  }
  return (
    <p>
      This MPN is a draft. It is sent for approval {waitsAtOnce(part) ? "too" : "with the part"}.
    </p>
  );
}

/** Why nothing is suggested, and what helps. */
function NoSuggestion({
  kpn,
  typed,
  found,
}: {
  kpn: string;
  typed: string;
  found: MpnSuggestions;
}) {
  const { known, known_state } = found;
  if (known && known_state === "discarded") {
    return (
      <p>
        {known.manufacturer} {known.mpn} was discarded.{" "}
        <Link to="/mpns/$id" params={{ id: known.id }}>
          Open it
        </Link>
      </p>
    );
  }
  if (known) return <p>This MPN is already listed for this part.</p>;
  return (
    <p>
      No MPN matches.{" "}
      <Link to="/mpns/new" search={{ mpn: typed, part: kpn }}>
        Create {typed}
      </Link>
    </p>
  );
}
