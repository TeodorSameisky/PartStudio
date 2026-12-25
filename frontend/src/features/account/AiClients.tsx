import { useSuspenseQuery } from "@tanstack/react-query";
import { Pencil } from "lucide-react";
import { api, type ConnectedClient, type OwnConnections, read } from "@/api";
import { useSession } from "@/app/session";
import { Disconnect, usePrivilegeNames } from "@/features/shared/Clients";
import { PrivilegeFields } from "@/features/shared/PrivilegeFields";
import { connectionsQuery } from "@/features/shared/queries";
import { count } from "@/format";
import { Actions, Button, IconButton } from "@/ui/Button";
import { CopyText } from "@/ui/CopyText";
import { Dialog } from "@/ui/Dialog";
import { Form, FormError, useForm } from "@/ui/Form";
import { Page, Section } from "@/ui/Page";
import { type Column, Table } from "@/ui/Table";
import { Day } from "@/ui/Time";
import { AccountTabs } from "./AccountPage";

/** The AI clients that read PartStudio in the name of this person. */
export function AiClients() {
  const session = useSession();
  const { data: own } = useSuspenseQuery(connectionsQuery);
  return (
    <Page title="Account" tab="AI clients" tabs={<AccountTabs />}>
      {session.ai_clients ? (
        <>
          <Connect own={own} />
          {own.clients.length > 0 && <Connections own={own} />}
        </>
      ) : (
        <p>AI clients are turned off on this server.</p>
      )}
    </Page>
  );
}

function Connect({ own }: { own: OwnConnections }) {
  return (
    <Section
      title="Connect a client"
      note="An AI client, such as Claude, can answer questions about parts, products and BOMs. It can only read, and you choose what."
    >
      {own.possible.length > 0 ? (
        <>
          <p>
            Add this address in the client as a remote MCP server. It then opens PartStudio, where
            you decide what it may see.
          </p>
          <CopyText text={own.address} label="Copy the address" />
          <p>In Claude Code:</p>
          <CopyText
            text={`claude mcp add --transport http partstudio ${own.address}`}
            label="Copy the command"
          />
        </>
      ) : (
        <p>You have no privileges that an AI client could use.</p>
      )}
    </Section>
  );
}

function Connections({ own }: { own: OwnConnections }) {
  const nameOf = usePrivilegeNames();
  const columns: Column<ConnectedClient>[] = [
    { key: "name", header: "Client", main: true, cell: (client) => client.name },
    {
      key: "privileges",
      header: "It may",
      cell: (client) => client.privileges.map(nameOf).join(", "),
    },
    {
      key: "created",
      header: "Connected",
      tight: true,
      cell: (client) => <Day at={client.created_at} />,
    },
    {
      key: "used",
      header: "Last used",
      tight: true,
      cell: (client) => (client.last_used_at ? <Day at={client.last_used_at} /> : "Never"),
    },
    {
      key: "actions",
      header: "Actions",
      actions: true,
      cell: (client) => (
        <>
          <Dialog
            trigger={
              <IconButton
                icon={Pencil}
                label={`Change what ${client.name} may see`}
                hint="Change what it may see"
              />
            }
            title={`What ${client.name} may see`}
          >
            {(close) => <PrivilegesForm client={client} own={own} close={close} />}
          </Dialog>
          <Disconnect client={client} />
        </>
      ),
    },
  ];
  return (
    <Section
      title="Your connections"
      note={`They pause when you have not signed in to PartStudio for ${count(own.sign_in_days, "day")}, and continue after your next sign-in.`}
    >
      <Table
        label="Your connections"
        columns={columns}
        rows={own.clients}
        rowKey={(client) => client.id}
      />
    </Section>
  );
}

function PrivilegesForm({
  client,
  own,
  close,
}: {
  client: ConnectedClient;
  own: OwnConnections;
  close: () => void;
}) {
  const form = useForm({
    initial: { privileges: client.privileges },
    send: (body) =>
      read(
        api.PUT("/api/v1/connections/{connection_id}", {
          params: { path: { connection_id: client.id } },
          body,
        }),
      ),
    done: close,
  });
  return (
    <Form form={form} guard={false}>
      <PrivilegeFields {...form.field("privileges")} possible={own.possible} />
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
