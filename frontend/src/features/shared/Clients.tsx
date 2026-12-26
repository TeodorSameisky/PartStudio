/** What the own AI clients and the administration of all of them have in common. */
import { api, type ClientChoice, type ConnectedClient, type Privilege, read } from "@/api";
import type { Bound } from "@/ui/Field";
import { Disconnect } from "./Disconnect";
import { PrivilegeFields } from "./PrivilegeFields";

/** What a client may do. It reads, and it prepares what people then check. */
export function ClientChoices({
  possible,
  ...field
}: Bound<Privilege[]> & { possible: readonly ClientChoice[] }) {
  const groups = [
    { title: "Read", choices: possible.filter((one) => !one.prepares) },
    { title: "Prepare", choices: possible.filter((one) => one.prepares) },
  ];
  return <PrivilegeFields {...field} groups={groups.filter(({ choices }) => choices.length > 0)} />;
}

export function DisconnectClient({ client, of }: { client: ConnectedClient; of?: string }) {
  return (
    <Disconnect
      name={client.name}
      of={of}
      send={() =>
        read(
          api.DELETE("/api/v1/connections/{connection_id}", {
            params: { path: { connection_id: client.id } },
          }),
        )
      }
    />
  );
}
