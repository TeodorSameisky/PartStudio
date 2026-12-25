import { keepPreviousData, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link, useNavigate } from "@tanstack/react-router";
import { api, type PersonDetail, type RoleDetail, read } from "@/api";
import { Sub } from "@/features/shared/Names";
import { listed } from "@/format";
import { ActionDialog } from "@/ui/ActionDialog";
import { Actions, Button, ButtonLink } from "@/ui/Button";
import { Loaded, Muted } from "@/ui/Feedback";
import { CheckField, Filters, SearchField } from "@/ui/Field";
import { Form, FormError, FormGroup, useForm } from "@/ui/Form";
import { notify } from "@/ui/Notices";
import { Page, Section } from "@/ui/Page";
import { Pager } from "@/ui/Pager";
import { Avatar } from "@/ui/People";
import { Status } from "@/ui/Status";
import { type Column, Table } from "@/ui/Table";
import { Day } from "@/ui/Time";
import styles from "./Admin.module.css";
import { adminQueries } from "./queries";

const listRoute = getRouteApi("/admin/people");
const personRoute = getRouteApi("/admin/people/$id");

/** Every role once, no matter whether it comes from here, from a group or from both. */
function roleNames(detail: PersonDetail): string {
  return [...new Set(detail.roles.map((role) => role.name))].join(", ");
}

const columns: Column<PersonDetail>[] = [
  {
    key: "name",
    header: "Name",
    main: true,
    cell: ({ person, email, username }) => (
      <span className={styles.person}>
        <Avatar person={person} />
        <span>
          <Link to="/admin/people/$id" params={{ id: person.id }}>
            {person.name}
          </Link>
          <Sub>{email || username}</Sub>
        </span>
      </span>
    ),
  },
  {
    key: "roles",
    header: "Roles",
    cell: (detail) =>
      detail.emergency ? "Emergency administrator" : roleNames(detail) || <Muted>None</Muted>,
  },
  {
    key: "active",
    header: "Status",
    cell: ({ active }) =>
      active ? (
        <Status tone="good">May sign in</Status>
      ) : (
        <Status tone="bad">May not sign in</Status>
      ),
  },
  {
    key: "last",
    header: "Last sign-in",
    tight: true,
    cell: ({ last_sign_in }) => (last_sign_in ? <Day at={last_sign_in} /> : <Muted>Never</Muted>),
  },
];

export function PeopleTab() {
  const search = listRoute.useSearch();
  const navigate = listRoute.useNavigate();
  const found = useQuery({ ...adminQueries.people(search), placeholderData: keepPreviousData });
  return (
    <Section title="People" note="People appear here after they first sign in.">
      <Filters>
        <SearchField
          label="Name or email"
          value={search.q ?? ""}
          onChange={(q) => navigate({ search: { q: q || undefined }, replace: true })}
        />
      </Filters>
      <Loaded query={found}>
        {(data) => (
          <>
            <Table
              label="People"
              columns={columns}
              rows={data.items}
              rowKey={({ person }) => person.id}
              busy={found.isPlaceholderData}
              empty="Nobody matches."
            />
            <Pager
              page={data.page}
              pageSize={data.page_size}
              total={data.total}
              one="person"
              many="people"
              onPage={(page) => navigate({ search: (before) => ({ ...before, page }) })}
            />
          </>
        )}
      </Loaded>
    </Section>
  );
}

export function PersonPage() {
  const { id } = personRoute.useParams();
  const { data: detail } = useSuspenseQuery(adminQueries.person(id));
  const { data: roles } = useSuspenseQuery(adminQueries.roles());
  const { person } = detail;
  return (
    <Page
      title={person.name}
      lead={detail.email}
      size="narrow"
      trail={[
        <Link key="people" to="/admin/people">
          People
        </Link>,
      ]}
      meta={
        <Muted>
          {detail.last_sign_in ? (
            <>
              Last sign-in on <Day at={detail.last_sign_in} />
            </>
          ) : (
            "Never signed in"
          )}
        </Muted>
      }
    >
      {person.picture && (
        <div className={styles.portrait}>
          <Avatar person={person} large />
          <RemovePicture detail={detail} />
        </div>
      )}
      <PersonForm detail={detail} roles={roles} />
    </Page>
  );
}

function RemovePicture({ detail: { person } }: { detail: PersonDetail }) {
  return (
    <ActionDialog
      trigger={<Button look="quiet">Remove picture</Button>}
      title={`Remove the picture of ${person.name}?`}
      button="Remove"
      bad
      reason={false}
      send={() =>
        read(
          api.DELETE("/api/v1/people/{person_id}/picture", {
            params: { path: { person_id: person.id } },
          }),
        )
      }
    />
  );
}

function PersonForm({ detail, roles }: { detail: PersonDetail; roles: RoleDetail[] }) {
  const navigate = useNavigate();
  const { person, active } = detail;
  const manual = detail.roles.filter((role) => role.source === "manual");
  const groups = detail.roles.filter((role) => role.source === "group");
  const form = useForm({
    initial: { roles: manual.map((role) => role.id), active },
    send: (body) =>
      read(
        api.PUT("/api/v1/people/{person_id}", {
          params: { path: { person_id: person.id } },
          body,
        }),
      ),
    done: () => {
      notify(`${person.name} was saved.`);
      navigate({ to: "/admin/people", replace: true });
    },
  });
  const chosen = form.values.roles;
  const toggle = (id: string, on: boolean) =>
    form.set({ roles: on ? [...chosen, id] : chosen.filter((one) => one !== id) });
  return (
    <Form form={form}>
      <FormGroup title="Roles assigned here">
        {roles.map((role) => (
          <CheckField
            key={role.id}
            name={role.id}
            label={role.name}
            hint={role.description}
            value={chosen.includes(role.id)}
            onChange={(on) => toggle(role.id, on)}
          />
        ))}
      </FormGroup>
      {groups.length > 0 && (
        <p>
          From sign-in groups: {listed(groups.map((role) => role.name))}. Change these in the
          sign-in provider.
        </p>
      )}
      <CheckField {...form.field("active")} label="May sign in" />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          Save
        </Button>
        <ButtonLink to="/admin/people" look="quiet">
          Cancel
        </ButtonLink>
      </Actions>
    </Form>
  );
}
