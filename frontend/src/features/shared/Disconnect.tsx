import { Unplug } from "lucide-react";
import { ActionDialog } from "@/ui/ActionDialog";
import { IconButton } from "@/ui/Button";

/** Ends the access of another program. */
export function Disconnect({
  name,
  of,
  send,
}: {
  name: string;
  /** The person, where somebody else ends it. */
  of?: string | undefined;
  send: () => Promise<unknown>;
}) {
  const full = of ? `${name} of ${of}` : name;
  return (
    <ActionDialog
      trigger={<IconButton icon={Unplug} label={`Disconnect ${full}`} hint="Disconnect" />}
      title={`Disconnect ${full}?`}
      text="It has to be connected again before it can read anything."
      button="Disconnect"
      bad
      reason={false}
      send={send}
    />
  );
}
