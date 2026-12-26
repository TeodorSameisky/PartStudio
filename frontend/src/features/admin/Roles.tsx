import { useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link, useNavigate } from "@tanstack/react-router";
import { Plus, Trash2, X } from "lucide-react";
import { api, type GroupRole, type RoleDetail, read } from "@/api";
import { PrivilegeFields } from "@/features/shared/PrivilegeFields";
import { privilegesQuery } from "@/features/shared/queries";
import { count } from "@/format";
import { ActionDialog } from "@/ui/ActionDialog";
import { Actions, Button, ButtonLink, IconButton, IconLink } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { Muted } from "@/ui/Feedback";
import { SelectField, TextField } from "@/ui/Field";
import { Form, FormError, type FormState, useForm } from "@/ui/Form";
import { notify } from "@/ui/Notices";
import { Page, Section } from "@/ui/Page";
import { type Column, Table } from "@/ui/Table";
import { adminQueries } from "./queries";

const roleRoute = getRouteApi("/admin/roles/$id");

export function RolesTab() {
  const { data: roles } = useSuspenseQuery(adminQueries.roles());
  const { data: privileges } = useSuspenseQuery(privilegesQuery);
  const columns: Column<RoleDetail>[] = [
    {
      key: "name",
      header: "Name",
      main: true,
      cell: (role) => (
        <Link to="/admin/roles/$id" params={{ id: role.id }}>
          {role.name}
        </Link>
      ),
    },
    { key: "description", header: "Description", cell: (role) => role.description },
    {
      key: "privileges",
      header: "Privileges",
      tight: true,
      cell: (role) => `${role.privileges.length} of ${privileges.length}`,
    },
    {
      key: "people",
      header: "Used by",
      tight: true,
      cell: (role) => <UsedBy role={role} />,
    },
  ];
  return (
    <Section
      title="Roles"
      note="A role is a set of privileges. People can have several."
      tools={<IconLink to="/admin/roles/new" icon={Plus} label="New role" />}
    >
      <Table label="Roles" columns={columns} rows={roles} rowKey={(role) => role.id} />
    </Section>
  );
}

function UsedBy({ role }: { role: RoleDetail }) {
  const words = [
    role.people > 0 && count(role.people, "person", "people"),
    role.groups > 0 && count(role.groups, "group"),
  ].filter(Boolean);
  return words.length > 0 ? words.join(", ") : <Muted>Nobody</Muted>;
}

type RoleValues = Pick<RoleDetail, "name" | "description" | "privileges">;

function RoleFields({ form }: { form: FormState<RoleValues> }) {
  const { data: privileges } = useSuspenseQuery(privilegesQuery);
  const areas = Map.groupBy(privileges, (one) => one.area);
  const groups = [...areas].map(([title, choices]) => ({ title, choices }));
  return (
    <>
      <TextField {...form.field("name")} label="Name" />
      <TextField {...form.field("description")} label="Description" optional />
      <PrivilegeFields {...form.field("privileges")} groups={groups} />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          Save
        </Button>
        <ButtonLink to="/admin/roles" look="quiet">
          Cancel
        </ButtonLink>
      </Actions>
    </>
  );
}

const trail = [
  <Link key="roles" to="/admin/roles">
    Roles
  </Link>,
];

export function RoleNew() {
  const navigate = useNavigate();
  const form = useForm({
    initial: { name: "", description: "", privileges: [] } as RoleValues,
    send: (body) => read(api.POST("/api/v1/roles", { body })),
    done: ({ name }) => {
      notify(`The role ${name} was created.`);
      navigate({ to: "/admin/roles", replace: true });
    },
  });
  return (
    <Page title="New role" trail={trail}>
      <Form form={form}>
        <RoleFields form={form} />
      </Form>
    </Page>
  );
}

export function RolePage() {
  const { id } = roleRoute.useParams();
  const { data: role } = useSuspenseQuery(adminQueries.role(id));
  return (
    <Page
      title={role.name}
      trail={trail}
      meta={<UsedBy role={role} />}
      tools={role.people + role.groups === 0 && <DeleteRole role={role} />}
    >
      <RoleForm role={role} />
    </Page>
  );
}

function RoleForm({ role }: { role: RoleDetail }) {
  const navigate = useNavigate();
  const { id, name, description, privileges } = role;
  const form = useForm({
    initial: { name, description, privileges },
    send: (body) =>
      read(api.PUT("/api/v1/roles/{role_id}", { params: { path: { role_id: id } }, body })),
    done: (saved) => {
      notify(`The role ${saved.name} was saved.`);
      navigate({ to: "/admin/roles", replace: true });
    },
  });
  return (
    <Form form={form}>
      <RoleFields form={form} />
    </Form>
  );
}

function DeleteRole({ role }: { role: RoleDetail }) {
  const navigate = useNavigate();
  return (
    <ActionDialog
      trigger={<IconButton icon={Trash2} label="Delete" />}
      title={`Delete the role ${role.name}?`}
      text="Nobody uses it."
      button="Delete"
      bad
      reason={false}
      send={() =>
        read(api.DELETE("/api/v1/roles/{role_id}", { params: { path: { role_id: role.id } } }))
      }
      done={() => navigate({ to: "/admin/roles", replace: true })}
    />
  );
}

// --- Groups of the sign-in provider ---

export function GroupsTab() {
  const { data: groups } = useSuspenseQuery(adminQueries.groups());
  const { data: roles } = useSuspenseQuery(adminQueries.roles());
  const columns: Column<GroupRole>[] = [
    { key: "group", header: "Sign-in group", main: true, cell: (one) => one.group },
    {
      key: "role",
      header: "Role",
      cell: (one) => (
        <Link to="/admin/roles/$id" params={{ id: one.role_id }}>
          {one.role}
        </Link>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      actions: true,
      cell: (one) => <RemoveGroup group={one} />,
    },
  ];
  return (
    <Section
      title="Groups"
      note="Members of a group of the sign-in provider receive its role each time they sign in."
      tools={
        <Dialog trigger={<IconButton icon={Plus} label="Add a group" />} title="Add a group">
          {(close) => <GroupForm roles={roles} close={close} />}
        </Dialog>
      }
    >
      <Table
        label="Groups"
        columns={columns}
        rows={groups}
        rowKey={(one) => one.id}
        empty="No group gives a role yet."
      />
    </Section>
  );
}

function RemoveGroup({ group: { id, group, role } }: { group: GroupRole }) {
  return (
    <ActionDialog
      trigger={<IconButton icon={X} label={`Remove ${group} for ${role}`} hint="Remove" />}
      title={`Remove the group ${group}?`}
      text={`Its members lose the role ${role} at their next sign-in.`}
      button="Remove"
      bad
      reason={false}
      send={() =>
        read(
          api.DELETE("/api/v1/group-roles/{group_role_id}", {
            params: { path: { group_role_id: id } },
          }),
        )
      }
    />
  );
}

function GroupForm({ roles, close }: { roles: RoleDetail[]; close: () => void }) {
  const form = useForm({
    initial: { group: "", role_id: roles[0]?.id ?? "" },
    send: (body) => read(api.POST("/api/v1/group-roles", { body })),
    done: close,
  });
  return (
    <Form form={form} guard={false}>
      <TextField
        {...form.field("group")}
        label="Sign-in group"
        hint="Exactly as the sign-in provider sends it. For Entra ID that is the object ID."
      />
      <SelectField
        {...form.field("role_id")}
        label="Role"
        options={roles.map((role) => [role.id, role.name])}
      />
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
