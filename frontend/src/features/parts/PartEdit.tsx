import { useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link, useNavigate } from "@tanstack/react-router";
import { api, type CategoryInfo, type OrganisationInfo, type PartDraft, read } from "@/api";
import { MoveText } from "@/features/reviews/Move";
import { everyone, SEND, SendFields, type SendValues, sendFrom } from "@/features/shared/Send";
import { Actions, Button, ButtonLink } from "@/ui/Button";
import { SelectField, TextArea, TextField } from "@/ui/Field";
import { Form, FormError, FormRow, type FormState, useForm } from "@/ui/Form";
import { notify } from "@/ui/Notices";
import { Banner, Page } from "@/ui/Page";
import { approvedHint, ParameterFields, type PartValues, valuesFor } from "./ParameterFields";
import { categoryQueries, organisationQueries, partQueries } from "./queries";

const route = getRouteApi("/parts/$kpn/edit");

/** What identifies the part. It can be corrected until somebody approves the part. */
interface Identity {
  organisation: string;
  category: string;
  kpn: string;
}

interface Values extends PartValues, SendValues, Identity {
  reason: string;
}

/** Changes a draft, or starts the next revision of an approved part when it is saved. */
export function PartEdit() {
  const { kpn } = route.useParams();
  const { data: draft } = useSuspenseQuery(partQueries.draft(kpn));
  return (
    <Page
      title={`Edit ${kpn}`}
      lead={draft.category_name}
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
      {draft.move && (
        <Banner>
          <MoveText move={draft.move} />
        </Banner>
      )}
      {draft.approved_number !== null && (
        <p>
          Draft of revision {draft.number}. Revision {draft.approved_number} stays valid until your
          change is approved.
        </p>
      )}
      <EditForm key={draft.source} draft={draft} />
    </Page>
  );
}

function EditForm({ draft }: { draft: PartDraft }) {
  const navigate = useNavigate();
  const { data: categories } = useSuspenseQuery(categoryQueries.all());
  const { data: organisations } = useSuspenseQuery(organisationQueries.all());
  const { kpn } = draft;
  const form: FormState<Values> = useForm({
    initial: {
      kpn,
      organisation: draft.organisation.id,
      category: draft.category,
      description: draft.description,
      notes: draft.notes,
      values: Object.fromEntries(draft.values.map((one) => [one.parameter.id, one.text])),
      reason: draft.change_reason,
      ...everyone,
    },
    send: ({ to, message, organisation, category: code, kpn: number, ...part }, button) => {
      const { source, version, can_identify } = draft;
      const body = {
        ...part,
        values: moved ? valuesFor(category, part.values) : part.values,
        identity: can_identify ? { organisation, category: code, kpn: number } : null,
        source,
        version,
        send: sendFrom({ to, message }, button),
      };
      return read(api.PUT("/api/v1/parts/{kpn}/draft", { params: { path: { kpn } }, body }));
    },
    done: ({ kpn }, button) => {
      notify(button === SEND ? `${kpn} was sent for approval.` : "The draft was saved.");
      navigate({ to: "/parts/$kpn", params: { kpn }, replace: true });
    },
  });
  const moved = form.values.category !== draft.category;
  const category = categories.find((one) => one.code === form.values.category);
  const parameters = moved
    ? (category?.parameters ?? []).map((parameter) => ({ parameter }))
    : draft.values;

  return (
    <Form form={form}>
      {draft.can_identify && (
        <IdentityFields
          form={form}
          draft={draft}
          categories={categories}
          organisations={organisations}
        />
      )}
      <TextField
        {...form.field("description")}
        label="Description"
        hint={approvedHint(draft.approved_description)}
      />
      <FormRow>
        <ParameterFields form={form} parameters={parameters} />
      </FormRow>
      <TextArea
        {...form.field("notes")}
        label="Notes"
        optional
        hint={approvedHint(draft.approved_notes)}
      />
      {draft.needs_reason && (
        <TextArea {...form.field("reason")} label="What do you change, and why?" rows={2} />
      )}
      <SendFields kind="part_revision" form={form} />
      <FormError form={form} />
      <Actions>
        <Button type="submit" value={SEND} look="main" busy={form.busy}>
          Send for approval
        </Button>
        <Button type="submit" value="save" busy={form.busy}>
          Save as draft
        </Button>
        <ButtonLink to="/parts/$kpn" params={{ kpn }} look="quiet">
          Cancel
        </ButtonLink>
      </Actions>
    </Form>
  );
}

function IdentityFields({
  form,
  draft,
  categories,
  organisations,
}: {
  form: FormState<Identity>;
  draft: PartDraft;
  categories: CategoryInfo[];
  organisations: OrganisationInfo[];
}) {
  // What the part has now stays possible, even if it takes no new parts any more.
  const owners = organisations.filter(
    (one) => one.takes_existing || one.pattern || one.id === draft.organisation.id,
  );
  const kinds = categories.filter((one) => one.active || one.code === draft.category);
  return (
    <>
      {owners.length > 1 && (
        <SelectField
          {...form.field("organisation")}
          label="Organisation"
          options={owners.map((one) => [one.id, one.name] as const)}
        />
      )}
      <SelectField
        {...form.field("category")}
        label="Category"
        options={kinds.map((one) => [one.code, `${one.code} ${one.name}`] as const)}
      />
      <TextField
        {...form.field("kpn")}
        label="Part number"
        hint={
          form.values.kpn.trim() === draft.kpn
            ? "It can be corrected until the part is approved."
            : `BOMs and libraries that contain ${draft.kpn} do not find the part any more.`
        }
        maxLength={60}
      />
    </>
  );
}
