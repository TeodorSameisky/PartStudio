/** What the own AI clients and the administration of all of them have in common. */
import { useSuspenseQuery } from "@tanstack/react-query";
import { Unplug } from "lucide-react";
import { api, type ConnectedClient, type Privilege, read } from "@/api";
import { ActionDialog } from "@/ui/ActionDialog";
import { IconButton } from "@/ui/Button";
import { privilegesQuery } from "./queries";

export function usePrivilegeNames(): (privilege: Privilege) => string {
  const { data } = useSuspenseQuery(privilegesQuery);
  return (privilege) => data.find((one) => one.code === privilege)?.label ?? privilege;
}

export function Disconnect({ client, of }: { client: ConnectedClient; of?: string }) {
  const name = of ? `${client.name} of ${of}` : client.name;
  return (
    <ActionDialog
      trigger={<IconButton icon={Unplug} label={`Disconnect ${name}`} hint="Disconnect" />}
      title={`Disconnect ${name}?`}
      text="It has to be connected again before it can read anything."
      button="Disconnect"
      bad
      reason={false}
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
