import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link, useNavigate } from "@tanstack/react-router";
import { useDeferredValue } from "react";
import { api, type MpnDetail, type Rohs, read, type SendForApproval } from "@/api";
import { RestrictionField, waitsAtOnce } from "@/features/parts/PartMpns";
import { partQueries } from "@/features/parts/queries";
import { manufacturerNames } from "@/features/shared/queries";
import { everyone, SEND, SendFields, type SendValues, sendFrom } from "@/features/shared/Send";
import { rohs } from "@/labels";
import { Actions, Button, ButtonLink } from "@/ui/Button";
import { CheckField, optionsOf, SelectField, TextArea, TextField } from "@/ui/Field";
import { Form, FormError, FormRow, type FormState, useForm } from "@/ui/Form";
import { notify } from "@/ui/Notices";
import { Page } from "@/ui/Page";
import { Suggest } from "@/ui/Suggest";
import { CheckFields, type CheckValues, checkFrom, noCheck } from "./CheckFields";
import styles from "./Mpn.module.css";
import { mpnQueries } from "./queries";

interface Details {
  manufacturer: string;
  mpn: string;
  description: string;
  datasheet_url: string;
  rohs: Rohs;
  custom_made: boolean;
  notes: string;
  confirmed: boolean;
}

const newRoute = getRouteApi("/mpns/new");
const editRoute = getRouteApi("/mpns/$id/edit");

const blank: Details & CheckValues = {
  manufacturer: "",
  mpn: "",
  description: "",
  datasheet_url: "",
  rohs: "unknown",
  custom_made: false,
  notes: "",
  confirmed: false,
  ...noCheck,
};

function enter(
  { status, source, last_buy_date, ...details }: Details & CheckValues,
  send: SendForApproval | null,
  part = { for_part: "", restriction: "" },
) {
  const check = status === "unknown" ? null : checkFrom({ status, source, last_buy_date });
  return read(api.POST("/api/v1/mpns", { body: { ...details, check, send, ...part } }));
}

export function MpnNew() {
  const { part } = newRoute.useSearch();
  return part ? <NewForPart kpn={part} /> : <NewForList />;
}

/** One button enters the MPN and proposes it for the part, and leads back there. */
function NewForPart({ kpn }: { kpn: string }) {
  const navigate = useNavigate();
  const { mpn = "" } = newRoute.useSearch();
  const { data: part } = useSuspenseQuery(partQueries.one(kpn));
  const atOnce = waitsAtOnce(part);
  const form = useForm({
    initial: { ...blank, mpn, restriction: "" },
    // The server sends both for approval, as soon as the part is.
    send: ({ restriction, ...values }) => enter(values, null, { for_part: kpn, restriction }),
    done: (made) => {
      notify(atOnce ? `${made.mpn} was sent for approval.` : `${made.mpn} was added to ${kpn}.`);
      navigate({ to: "/parts/$kpn", params: { kpn }, replace: true });
    },
  });
  return (
    <Page
      title={`New MPN for ${kpn}`}
      lead={part.description}
      size="narrow"
      trail={[
        <Link key="parts" to="/parts">
          Parts
        </Link>,
        <Link key="part" to="/parts/$kpn" params={{ kpn }}>
          {kpn}
        </Link>,
      ]}
    >
      <Form form={form}>
        <DetailFields form={form} />
        <CheckFields form={form} />
        <RestrictionField field={form.field("restriction")} />
        {!atOnce && <p>The MPN is sent for approval with the part.</p>}
        <Doubts form={form} />
        <Actions>
          <Button type="submit" look="main" busy={form.busy}>
            {atOnce ? "Send for approval" : "Add to the part"}
          </Button>
          <ButtonLink to="/parts/$kpn" params={{ kpn }} look="quiet">
            Cancel
          </ButtonLink>
        </Actions>
      </Form>
    </Page>
  );
}

function NewForList() {
  const navigate = useNavigate();
  const { mpn = "" } = newRoute.useSearch();
  const form = useForm({
    initial: { ...blank, mpn, ...everyone },
    send: ({ to, message, ...values }, button) => enter(values, sendFrom({ to, message }, button)),
    done: (made, button) => {
      notify(
        button === SEND
          ? `${made.mpn} was sent for approval.`
          : `${made.mpn} was saved as a draft.`,
      );
      navigate({ to: "/mpns/$id", params: { id: made.id }, replace: true });
    },
  });
  return (
    <Page
      title="New MPN"
      size="narrow"
      trail={[
        <Link key="mpns" to="/mpns">
          MPNs
        </Link>,
      ]}
    >
      <Form form={form}>
        <DetailFields form={form} />
        <CheckFields form={form} />
        <SendFields kind="mpn" form={form} />
        <Doubts form={form} />
        <Actions>
          <Button type="submit" value={SEND} look="main" busy={form.busy}>
            Send for approval
          </Button>
          <Button type="submit" value="save" busy={form.busy}>
            Save as draft
          </Button>
          <ButtonLink to="/mpns" look="quiet">
            Cancel
          </ButtonLink>
        </Actions>
      </Form>
    </Page>
  );
}

export function MpnEdit() {
  const { id } = editRoute.useParams();
  const { data: mpn } = useSuspenseQuery(mpnQueries.one(id));
  return (
    <Page
      title={`Edit ${mpn.mpn}`}
      lead={mpn.manufacturer}
      size="narrow"
      trail={[
        <Link key="mpns" to="/mpns">
          MPNs
        </Link>,
        <Link key="mpn" to="/mpns/$id" params={{ id }}>
          {mpn.mpn}
        </Link>,
      ]}
    >
      <EditForm mpn={mpn} />
    </Page>
  );
}

function EditForm({ mpn }: { mpn: MpnDetail }) {
  const navigate = useNavigate();
  const { id, version } = mpn;
  const approved = mpn.state === "approved";
  const form = useForm({
    initial: {
      manufacturer: mpn.manufacturer,
      mpn: mpn.mpn,
      description: mpn.description,
      datasheet_url: mpn.datasheet_url,
      rohs: mpn.rohs,
      custom_made: mpn.custom_made,
      notes: mpn.notes,
      confirmed: false,
      reason: "",
      ...everyone,
    } as Details & SendValues & { reason: string },
    send: ({ to, message, ...details }, button) => {
      const body = { ...details, version, send: sendFrom({ to, message }, button) };
      return read(api.PUT("/api/v1/mpns/{mpn_id}", { params: { path: { mpn_id: id } }, body }));
    },
    done: (_, button) => {
      notify(button === SEND ? `${mpn.mpn} was sent for approval.` : `${mpn.mpn} was saved.`);
      navigate({ to: "/mpns/$id", params: { id }, replace: true });
    },
  });
  return (
    <Form form={form}>
      {approved && (
        <p>
          The manufacturer and the MPN are approved and cannot be changed any more. All other
          details can, without another approval.
        </p>
      )}
      <DetailFields form={form} fixed={approved} />
      {approved ? (
        <TextField {...form.field("reason")} label="What do you change, and why?" />
      ) : (
        <SendFields kind="mpn" form={form} />
      )}
      <Doubts form={form} />
      <Actions>
        {!approved && (
          <Button type="submit" value={SEND} look="main" busy={form.busy}>
            Send for approval
          </Button>
        )}
        <Button type="submit" value="save" look={approved ? "main" : "plain"} busy={form.busy}>
          {approved ? "Save" : "Save as draft"}
        </Button>
        <ButtonLink to="/mpns/$id" params={{ id }} look="quiet">
          Cancel
        </ButtonLink>
      </Actions>
    </Form>
  );
}

function DetailFields({ form, fixed = false }: { form: FormState<Details>; fixed?: boolean }) {
  const typed = useDeferredValue(form.values.manufacturer.trim());
  const { data } = useQuery({ ...manufacturerNames(typed), enabled: typed.length > 0 && !fixed });
  const makers = (data ?? []).filter((maker) => maker.name !== typed);
  // Whoever changes a name has not confirmed the new one.
  return (
    <>
      {!fixed && (
        <FormRow>
          <Suggest
            {...form.field("manufacturer")}
            label="Manufacturer"
            items={makers}
            itemKey={(maker) => maker.id}
            itemText={(maker) => maker.name}
            onChange={(text) => form.set({ manufacturer: text, confirmed: false })}
          />
          <TextField
            {...form.field("mpn")}
            label="MPN"
            onChange={(text) => form.set({ mpn: text, confirmed: false })}
          />
        </FormRow>
      )}
      <TextField {...form.field("description")} label="Description" optional />
      <FormRow>
        <TextField
          {...form.field("datasheet_url")}
          label="Address of the datasheet"
          type="url"
          optional
        />
        <SelectField {...form.field("rohs")} label="RoHS" options={optionsOf(rohs)} />
      </FormRow>
      <CheckField
        {...form.field("custom_made")}
        label="Made to our specification"
        hint="Such as a transformer or a cable. Distributors are not asked for its price."
      />
      <TextArea {...form.field("notes")} label="Notes" optional rows={2} />
    </>
  );
}

/** Unusual input is not wrong, but somebody has to look at it twice. */
function Doubts({ form }: { form: FormState<Details> }) {
  const { error, values, sent } = form;
  if (error?.code !== "needs_confirmation") return <FormError form={form} />;
  // The question is about what was sent, so it goes away when somebody corrects that.
  if (sent?.manufacturer !== values.manufacturer || sent.mpn !== values.mpn) return null;
  return (
    <div role="alert" className={styles.doubts}>
      {error.doubts.map((doubt) => (
        <p key={doubt}>{doubt}</p>
      ))}
      <CheckField {...form.field("confirmed")} label="This is correct" />
      {error.similar.length > 0 && (
        <Actions>
          {error.similar.map((maker) => (
            <Button key={maker.id} onClick={() => form.set({ manufacturer: maker.name })}>
              Use {maker.name}
            </Button>
          ))}
        </Actions>
      )}
    </div>
  );
}
