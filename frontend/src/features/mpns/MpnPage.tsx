import { useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link } from "@tanstack/react-router";
import { ClipboardCheck, History, Pencil } from "lucide-react";
import { api, type MpnDetail, type PartOfMpn, read } from "@/api";
import { useMay } from "@/app/session";
import { isSentWithPart, RemoveUse, UseState } from "@/features/parts/PartMpns";
import { DistributorPrices } from "@/features/pricing/DistributorPrices";
import { Offers } from "@/features/pricing/Offers";
import { Discarded, MoveText, WaitsFor } from "@/features/reviews/Move";
import { sendStep } from "@/features/reviews/steps";
import { Datasheet, PartLink, Sub } from "@/features/shared/Names";
import { StateStatus } from "@/features/shared/States";
import { ActionDialog } from "@/ui/ActionDialog";
import { Actions, Button, ButtonLink, IconButton, IconLink } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { Muted } from "@/ui/Feedback";
import { Form, FormError, useForm } from "@/ui/Form";
import { Banner, Columns, Page, Section } from "@/ui/Page";
import { type Column, Table } from "@/ui/Table";
import { Day } from "@/ui/Time";
import { CheckFields, checkFrom } from "./CheckFields";
import { MpnFacts } from "./MpnFacts";
import { mpnQueries } from "./queries";

const route = getRouteApi("/mpns/$id");

export function MpnPage() {
  const { id } = route.useParams();
  const { data: mpn } = useSuspenseQuery(mpnQueries.one(id));
  const may = useMay();

  const columns: Column<PartOfMpn>[] = [
    {
      key: "kpn",
      header: "Part number",
      main: true,
      cell: (use) => (
        <>
          <PartLink kpn={use.kpn} />
          {use.restriction && <Sub>{use.restriction}</Sub>}
        </>
      ),
    },
    { key: "description", header: "Description", cell: (use) => use.description },
    { key: "state", header: "Approval", cell: (use) => <UseState use={use} /> },
    {
      key: "actions",
      header: "Actions",
      actions: true,
      cell: (use) => <RemoveUse use={use} name={use.kpn} />,
    },
  ];

  return (
    <Page
      title={mpn.mpn}
      lead={mpn.description}
      trail={[
        <Link key="mpns" to="/mpns">
          MPNs
        </Link>,
        <Link key="maker" to="/manufacturers/$id" params={{ id: mpn.manufacturer_id }}>
          {mpn.manufacturer}
        </Link>,
      ]}
      meta={<StateStatus state={mpn.state} />}
      tools={
        <>
          <Datasheet mpn={mpn} />
          {mpn.can_edit && (
            <IconLink to="/mpns/$id/edit" params={{ id }} icon={Pencil} label="Edit" />
          )}
          <IconLink to="/mpns/$id/history" params={{ id }} icon={History} label="History" />
        </>
      }
    >
      <OpenMpn mpn={mpn} />
      <Columns facts={<Facts mpn={mpn} />}>
        <Section title="Used by">
          <Table
            label="Used by"
            columns={columns}
            rows={mpn.parts}
            rowKey={(use) => use.id}
            empty="No part uses this MPN."
          />
        </Section>
        {may("cost.view") && <Offers of="mpn" id={id} name={mpn.mpn} />}
        {!mpn.custom_made && mpn.state !== "discarded" && <DistributorPrices mpn={mpn} />}
      </Columns>
    </Page>
  );
}

/** What is still missing before it can be used. */
function OpenMpn({ mpn }: { mpn: MpnDetail }) {
  if (mpn.state === "approved") return null;
  if (mpn.state === "discarded") {
    return (
      <Banner tools={mpn.can_restore && <Restore mpn={mpn} />}>
        <Discarded what="This MPN" decision={mpn} />
      </Banner>
    );
  }
  const waiting = mpn.state === "in_review";
  return (
    <Banner
      tools={
        <ButtonLink to="/reviews/$kind/$id" params={{ kind: "mpn", id: mpn.id }}>
          {waiting ? "Open review" : "Review and send"}
        </ButtonLink>
      }
    >
      <p>
        {waiting ? "This MPN is in review." : "This MPN is a draft."}
        {isSentWithPart(mpn) && " It is sent for approval with its part."}
      </p>
      <Muted>
        {waiting ? <WaitsFor people={mpn.pending} /> : mpn.move && <MoveText move={mpn.move} />}
      </Muted>
    </Banner>
  );
}

function Restore({ mpn }: { mpn: MpnDetail }) {
  return (
    <ActionDialog
      trigger={<Button>Restore</Button>}
      title={`Restore ${mpn.mpn}?`}
      text="It becomes a draft again."
      button="Restore"
      reason={false}
      send={() => sendStep({ kind: "mpn", id: mpn.id, version: mpn.version }, "restore")}
    />
  );
}

function Facts({ mpn }: { mpn: MpnDetail }) {
  const may = useMay();
  return (
    <>
      <Section
        title="Details"
        tools={
          may("source.draft") &&
          mpn.state !== "discarded" && (
            <Dialog
              trigger={<IconButton icon={ClipboardCheck} label="Enter a status check" />}
              title={`Status of ${mpn.mpn}`}
              text="It counts at once for every part that uses this MPN."
            >
              {(close) => <CheckForm mpn={mpn} close={close} />}
            </Dialog>
          )
        }
      >
        <MpnFacts mpn={mpn} />
      </Section>
      {mpn.state === "approved" && mpn.decided_at && mpn.decided_by && (
        <Section title="Approval">
          <p>
            Approved on <Day at={mpn.decided_at} /> by {mpn.decided_by.name}.{" "}
            <Link to="/reviews/$kind/$id" params={{ kind: "mpn", id: mpn.id }}>
              Open review
            </Link>
          </p>
        </Section>
      )}
    </>
  );
}

function CheckForm({ mpn, close }: { mpn: MpnDetail; close: () => void }) {
  const form = useForm({
    initial: { status: mpn.status, source: "", last_buy_date: mpn.last_buy_date ?? "" },
    send: (values) =>
      read(
        api.POST("/api/v1/mpns/{mpn_id}/status-checks", {
          params: { path: { mpn_id: mpn.id } },
          body: checkFrom(values),
        }),
      ),
    done: close,
  });
  return (
    <Form form={form} guard={false}>
      <CheckFields form={form} />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          Save
        </Button>
        <Button onClick={close}>Cancel</Button>
      </Actions>
    </Form>
  );
}
