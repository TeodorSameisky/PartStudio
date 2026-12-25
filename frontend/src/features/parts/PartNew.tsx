import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link, useNavigate } from "@tanstack/react-router";
import { api, type CategoryInfo, type OrganisationInfo, read } from "@/api";
import { useMay } from "@/app/session";
import { everyone, SEND, SendFields, type SendValues, sendFrom } from "@/features/shared/Send";
import { listed } from "@/format";
import { Actions, Button, ButtonLink } from "@/ui/Button";
import { SelectField, TextArea, TextField } from "@/ui/Field";
import { Form, FormError, FormRow, type FormState, useForm } from "@/ui/Form";
import { notify } from "@/ui/Notices";
import { Page } from "@/ui/Page";
import { lastOrganisation, rememberOrganisation } from "./last-organisation";
import { ParameterFields, type PartValues, valuesFor } from "./ParameterFields";
import { categoryQueries, organisationQueries } from "./queries";

const route = getRouteApi("/parts/new");

interface Values extends PartValues, SendValues {
  organisation: string;
  category: string;
  kpn: string;
  /** The part already has a number, although PartStudio could issue one. */
  existing: boolean;
}

export function PartNew() {
  const { data: categories } = useSuspenseQuery(categoryQueries.all());
  const { data: organisations } = useSuspenseQuery(organisationQueries.all());
  const open = organisations.filter((one) => one.pattern || one.takes_existing);
  const missing =
    categories.length === 0
      ? "A part belongs to a category, and there is none yet. Administrators can create one."
      : open.length === 0 && "No organisation accepts new parts at the moment.";
  return (
    <Page
      title="New part"
      size="narrow"
      trail={[
        <Link key="parts" to="/parts">
          Parts
        </Link>,
      ]}
    >
      {missing ? <p>{missing}</p> : <NewPartForm categories={categories} organisations={open} />}
    </Page>
  );
}

/** What is already decided when the page opens: the only choice, or one that was made before. */
function given<Item>(items: Item[], ...wishes: ((item: Item) => boolean)[]): Item | undefined {
  if (items.length === 1) return items[0];
  for (const wish of wishes) {
    const found = items.find(wish);
    if (found) return found;
  }
  return undefined;
}

function NewPartForm({
  categories,
  organisations,
}: {
  categories: CategoryInfo[];
  organisations: OrganisationInfo[];
}) {
  const search = route.useSearch();
  const navigate = useNavigate();
  const may = useMay();
  // Reserved numbers can be entered even if the category is closed for new parts.
  const selectable = categories.filter((one) => one.active || may("import.run"));
  const initial: Values = {
    organisation:
      given(
        organisations,
        (one) => one.id === search.organisation,
        (one) => one.id === lastOrganisation(),
      )?.id ?? "",
    category: given(selectable, (one) => one.code === search.category)?.code ?? "",
    kpn: "",
    existing: false,
    description: "",
    notes: "",
    values: {},
    ...everyone,
  };
  const form: FormState<Values> = useForm({
    initial,
    send: ({ to, message, values, kpn, existing: _, ...part }, button) => {
      const body = {
        ...part,
        kpn: typed ? kpn : "",
        values: valuesFor(category, values),
        send: sendFrom({ to, message }, button),
      };
      return read(api.POST("/api/v1/parts", { body }));
    },
    done: ({ kpn, organisation }, button) => {
      rememberOrganisation(organisation.id);
      notify(button === SEND ? `${kpn} was sent for approval.` : `${kpn} was created as a draft.`);
      navigate({ to: "/parts/$kpn", params: { kpn }, replace: true });
    },
  });

  const category = categories.find((one) => one.code === form.values.category);
  const organisation = organisations.find((one) => one.id === form.values.organisation);
  const { data: numbers } = useQuery({
    ...organisationQueries.numbers(form.values.organisation, form.values.category),
    enabled: category !== undefined && organisation !== undefined,
  });
  const ranges = numbers?.open_ranges ?? [];
  const issued = Boolean(category?.active && organisation?.pattern);
  const takesTyped = Boolean(category?.active && organisation?.takes_existing) || ranges.length > 0;
  const mayType = takesTyped && (!organisation?.pattern || may("import.run"));
  const typed = mayType && (form.values.existing || !issued);

  return (
    <Form form={form}>
      {organisations.length > 1 && (
        <SelectField
          {...form.field("organisation")}
          label="Organisation"
          prompt="Choose an organisation"
          options={organisations.map((one) => [one.id, one.name] as const)}
        />
      )}
      <SelectField
        {...form.field("category")}
        label="Category"
        prompt="Choose a category"
        options={selectable.map((one) => [one.code, categoryName(one)] as const)}
      />
      {category && organisation && (
        <>
          {typed ? (
            <TextField
              {...form.field("kpn")}
              label="Part number"
              hint={
                <>
                  {organisation.takes_existing &&
                    "Exactly as it is used today. It can be corrected until the part is approved. "}
                  {ranges.length > 0 && `Reserved: ${listed(ranges)}. `}
                  {issued && (
                    <Button look="text" onClick={() => form.set({ existing: false })}>
                      It has none yet
                    </Button>
                  )}
                </>
              }
              maxLength={60}
            />
          ) : issued ? (
            <p>
              The part gets the next free number{numbers && `, probably ${numbers.next_kpn}`}. Its
              number and category cannot be changed later.
              {mayType && (
                <>
                  {" "}
                  <Button look="text" onClick={() => form.set({ existing: true })}>
                    It already has a number
                  </Button>
                </>
              )}
            </p>
          ) : (
            numbers && <p>This category accepts no new parts.</p>
          )}
          <TextField {...form.field("description")} label="Description" />
          <FormRow>
            <ParameterFields
              form={form}
              parameters={category.parameters.map((parameter) => ({ parameter }))}
            />
          </FormRow>
          <TextArea {...form.field("notes")} label="Notes" optional />
          <SendFields kind="part_revision" form={form} />
        </>
      )}
      <FormError form={form} />
      <Actions>
        <Button type="submit" value={SEND} look="main" busy={form.busy}>
          Send for approval
        </Button>
        <Button type="submit" value="save" busy={form.busy}>
          Save as draft
        </Button>
        <ButtonLink to="/parts" look="quiet">
          Cancel
        </ButtonLink>
      </Actions>
    </Form>
  );
}

function categoryName({ code, name, active }: CategoryInfo): string {
  return `${code} ${name}${active ? "" : " (closed for new parts)"}`;
}
