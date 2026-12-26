import { useSuspenseQuery } from "@tanstack/react-query";
import { api, type ClientRules, type ConnectedClient, read } from "@/api";
import { ClientChoices, DisconnectClient } from "@/features/shared/Clients";
import { Actions, Button } from "@/ui/Button";
import { Form, FormError, useForm } from "@/ui/Form";
import { notify } from "@/ui/Notices";
import { Section } from "@/ui/Page";
import { Person } from "@/ui/People";
import { type Column, Table } from "@/ui/Table";
import { Day } from "@/ui/Time";
import { adminQueries } from "./queries";

/** What AI clients may do at most, and all that people connected. */
export function ClientsTab() {
  const { data: rules } = useSuspenseQuery(adminQueries.clients());
  const columns: Column<ConnectedClient>[] = [
    {
      key: "person",
      header: "Person",
      main: true,
      cell: (client) => <Person person={client.person} />,
    },
    { key: "name", header: "Client", cell: (client) => client.name },
    { key: "privileges", header: "It may", cell: (client) => client.it_may },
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
      cell: (client) => <DisconnectClient client={client} of={client.person.name} />,
    },
  ];
  return (
    <>
      <Section
        title="Clients may at most"
        note="People can connect AI clients that work in PartStudio in their name. A client can never do more than its person, and never more than you allow here. What it prepares are drafts and proposals that only people can approve. Everything a client reads is sent to the company behind it."
      >
        <RulesForm rules={rules} />
      </Section>
      <Section title="Connections">
        <Table
          label="Connections"
          columns={columns}
          rows={rules.clients}
          rowKey={(client) => client.id}
          empty="Nobody has connected a client."
        />
      </Section>
    </>
  );
}

function RulesForm({ rules }: { rules: ClientRules }) {
  const form = useForm({
    initial: { allowed: rules.allowed },
    send: (body) => read(api.PUT("/api/v1/ai-clients", { body })),
    done: () => notify("Saved. It already applies to every connection."),
  });
  return (
    <Form form={form}>
      <ClientChoices {...form.field("allowed")} possible={rules.possible} />
      <FormError form={form} />
      <Actions>
        <Button type="submit" busy={form.busy}>
          Save
        </Button>
      </Actions>
    </Form>
  );
}
