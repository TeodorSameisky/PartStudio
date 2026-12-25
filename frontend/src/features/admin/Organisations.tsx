import { useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link, useNavigate } from "@tanstack/react-router";
import { Lock, Pencil, Plus, X } from "lucide-react";
import {
  api,
  type OrganisationDetail,
  type OrganisationInfo,
  type ReservedRange,
  read,
} from "@/api";
import { categoryQueries, organisationQueries } from "@/features/parts/queries";
import { count } from "@/format";
import { ActionDialog } from "@/ui/ActionDialog";
import { Actions, Button, IconButton } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { Muted } from "@/ui/Feedback";
import { CheckField, SelectField, TextField } from "@/ui/Field";
import { Form, FormError, FormRow, useForm } from "@/ui/Form";
import { Page, Section } from "@/ui/Page";
import { type Column, Table } from "@/ui/Table";
import { example } from "./pattern";

const route = getRouteApi("/admin/organisations/$id");

const columns: Column<OrganisationInfo>[] = [
  {
    key: "name",
    header: "Name",
    main: true,
    cell: (one) => (
      <Link to="/admin/organisations/$id" params={{ id: one.id }}>
        {one.name}
      </Link>
    ),
  },
  { key: "numbers", header: "Part numbers", cell: (one) => <Numbers organisation={one} /> },
  {
    key: "parts",
    header: "Parts",
    tight: true,
    cell: (one) => <PartsOf organisation={one} />,
  },
];

export function OrganisationsTab() {
  const { data: organisations } = useSuspenseQuery(organisationQueries.all());
  const navigate = useNavigate();
  return (
    <Section
      title="Organisations"
      note="They share the whole library, but each numbers its parts in its own way."
      tools={
        <Dialog
          trigger={<IconButton icon={Plus} label="New organisation" />}
          title="New organisation"
        >
          {(close) => (
            <OrganisationForm
              close={close}
              done={({ id }) => navigate({ to: "/admin/organisations/$id", params: { id } })}
            />
          )}
        </Dialog>
      }
    >
      <Table
        label="Organisations"
        columns={columns}
        rows={organisations}
        rowKey={(one) => one.id}
      />
    </Section>
  );
}

/** Where the numbers of new parts come from. */
function Numbers({ organisation }: { organisation: OrganisationInfo }) {
  const { pattern, takes_existing } = organisation;
  if (pattern) {
    return `Issued like ${example(pattern)}${takes_existing ? ", others can be entered" : ""}`;
  }
  return takes_existing ? "Entered by hand" : <Muted>Closed for new parts</Muted>;
}

function PartsOf({ organisation }: { organisation: OrganisationInfo }) {
  return (
    <Link to="/parts" search={{ organisation: organisation.id }}>
      {count(organisation.parts, "part")}
    </Link>
  );
}

export function OrganisationPage() {
  const { id } = route.useParams();
  const { data: organisation } = useSuspenseQuery(organisationQueries.one(id));
  return (
    <Page
      title={organisation.name}
      trail={[
        <Link key="organisations" to="/admin/organisations">
          Organisations
        </Link>,
      ]}
      meta={
        <>
          <PartsOf organisation={organisation} />
          <span>
            <Numbers organisation={organisation} />
          </span>
        </>
      }
      tools={
        <Dialog trigger={<IconButton icon={Pencil} label="Edit" />} title={organisation.name}>
          {(close) => <OrganisationForm organisation={organisation} close={close} />}
        </Dialog>
      }
    >
      {(organisation.pattern || organisation.ranges.length > 0) && (
        <Ranges organisation={organisation} />
      )}
    </Page>
  );
}

function OrganisationForm({
  organisation,
  close,
  done,
}: {
  organisation?: OrganisationDetail;
  close: () => void;
  done?: (saved: OrganisationDetail) => void;
}) {
  const form = useForm({
    initial: {
      name: organisation?.name ?? "",
      pattern: organisation?.pattern ?? "",
      takes_existing: organisation?.takes_existing ?? true,
    },
    send: (body) =>
      read(
        organisation
          ? api.PUT("/api/v1/organisations/{organisation_id}", {
              params: { path: { organisation_id: organisation.id } },
              body,
            })
          : api.POST("/api/v1/organisations", { body }),
      ),
    done: (saved) => {
      close();
      done?.(saved);
    },
  });
  const { pattern } = form.values;
  return (
    <Form form={form} guard={false}>
      <TextField {...form.field("name")} label="Name" />
      <TextField
        {...form.field("pattern")}
        label="Pattern for new numbers"
        hint={
          <>
            {"Write {category} for the code of the category and ### for the number that counts up."}
            {pattern.includes("#") && ` The first one is ${example(pattern.trim())}.`} Leave it
            empty if PartStudio should not issue numbers.
          </>
        }
        placeholder="{category}-###"
        optional
      />
      <CheckField
        {...form.field("takes_existing")}
        label="Existing numbers can be entered"
        hint={
          pattern.trim()
            ? "In any form, by people with the privilege “Enter existing part numbers”."
            : "In any form, by everybody who prepares parts."
        }
      />
      {organisation && organisation.parts > 0 && (
        <p>
          <Muted>The numbers of existing parts stay as they are.</Muted>
        </p>
      )}
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          {organisation ? "Save" : "Create"}
        </Button>
        <Button onClick={close}>Cancel</Button>
      </Actions>
    </Form>
  );
}

const rangeColumns: Column<ReservedRange>[] = [
  { key: "name", header: "Numbers", main: true, cell: (range) => range.name },
  { key: "reason", header: "Reason", cell: (range) => range.reason },
  {
    key: "used",
    header: "Used by",
    cell: (range) => (range.used ? count(range.used, "part") : <Muted>No part</Muted>),
  },
  {
    key: "state",
    header: "Status",
    cell: (range) => (range.closed ? <Muted>Closed</Muted> : "Open"),
  },
  {
    key: "actions",
    header: "Actions",
    actions: true,
    cell: (range) => !range.closed && <RangeActions range={range} />,
  },
];

function Ranges({ organisation }: { organisation: OrganisationDetail }) {
  return (
    <Section
      title="Reserved numbers"
      note="Numbers that look like the ones PartStudio issues, but already belong to a part. New parts skip them."
      tools={
        organisation.pattern && (
          <Dialog
            trigger={<IconButton icon={Plus} label="Reserve numbers" />}
            title="Reserve numbers"
          >
            {(close) => <RangeForm organisation={organisation} close={close} />}
          </Dialog>
        )
      }
    >
      <Table
        label="Reserved numbers"
        columns={rangeColumns}
        rows={organisation.ranges}
        rowKey={(range) => range.id}
        empty="No numbers are reserved."
      />
    </Section>
  );
}

function RangeActions({ range }: { range: ReservedRange }) {
  const params = { path: { range_id: range.id } };
  if (range.used === 0) {
    return (
      <ActionDialog
        trigger={<IconButton icon={X} label={`Remove ${range.name}`} hint="Remove" />}
        title={`Remove ${range.name}?`}
        text="New parts can then get these numbers."
        button="Remove"
        bad
        reason={false}
        send={() => read(api.DELETE("/api/v1/ranges/{range_id}", { params }))}
      />
    );
  }
  return (
    <ActionDialog
      trigger={<IconButton icon={Lock} label={`Close ${range.name}`} hint="Close" />}
      title={`Close ${range.name}?`}
      text="No more existing parts can be entered in it. New parts still skip its numbers."
      button="Close"
      reason={false}
      send={() => read(api.POST("/api/v1/ranges/{range_id}/close", { params }))}
    />
  );
}

function RangeForm({
  organisation,
  close,
}: {
  organisation: OrganisationDetail;
  close: () => void;
}) {
  const { data: categories } = useSuspenseQuery(categoryQueries.all());
  const form = useForm({
    initial: { category: "", first: "", last: "", reason: "" },
    send: ({ category, first, last, reason }) =>
      read(
        api.POST("/api/v1/organisations/{organisation_id}/ranges", {
          params: { path: { organisation_id: organisation.id } },
          body: { category, first: Number(first) || 0, last: Number(last) || 0, reason },
        }),
      ),
    done: close,
  });
  return (
    <Form form={form} guard={false}>
      {organisation.pattern.includes("{category}") && (
        <SelectField
          {...form.field("category")}
          label="Category"
          prompt="Choose a category"
          options={categories.map((one) => [one.code, `${one.code} ${one.name}`] as const)}
        />
      )}
      <FormRow>
        <TextField
          {...form.field("first")}
          label="First number"
          hint="1 for the first part"
          numeric
        />
        <TextField {...form.field("last")} label="Last number" hint="Included" numeric />
      </FormRow>
      <TextField {...form.field("reason")} label="What are they for?" />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          Reserve
        </Button>
        <Button onClick={close}>Cancel</Button>
      </Actions>
    </Form>
  );
}
