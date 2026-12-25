import { useQuery } from "@tanstack/react-query";
import { type ReactElement, useDeferredValue } from "react";
import { api, read } from "@/api";
import { Sub } from "@/features/shared/Names";
import { ActionDialog } from "@/ui/ActionDialog";
import { Actions, Button } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { TextArea } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";
import { Suggest } from "@/ui/Suggest";
import { partQueries } from "./queries";

/** Marks a part, so that everybody who has it on a BOM sees that they should replace it. */
export function DoNotUse({ kpn, trigger }: { kpn: string; trigger: ReactElement }) {
  return (
    <Dialog
      trigger={trigger}
      title={`Do not use ${kpn} any more?`}
      text="Every BOM with this part shows a warning. What is already released stays as it is."
    >
      {(close) => <DoNotUseForm kpn={kpn} close={close} />}
    </Dialog>
  );
}

function DoNotUseForm({ kpn, close }: { kpn: string; close: () => void }) {
  const form = useForm({
    initial: { replaced_by: "", reason: "" },
    send: (body) =>
      read(api.POST("/api/v1/parts/{kpn}/do-not-use", { params: { path: { kpn } }, body })),
    done: close,
  });
  const wanted = useDeferredValue(form.values.replaced_by.trim());
  const { data } = useQuery({
    ...partQueries.list({ q: wanted }),
    enabled: wanted.length > 0,
  });
  const others = (data?.items ?? []).filter((part) => part.kpn !== kpn && !part.do_not_use);

  return (
    <Form form={form} guard={false}>
      <Suggest
        {...form.field("replaced_by")}
        label="Replaced by"
        optional
        placeholder="Part number or description"
        items={others.slice(0, 8)}
        itemKey={(part) => part.kpn}
        itemText={(part) => part.kpn}
        show={(part) => (
          <>
            {part.kpn} <Sub>{part.description}</Sub>
          </>
        )}
      />
      <TextArea {...form.field("reason")} label="Reason" rows={2} />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="bad" busy={form.busy}>
          Do not use
        </Button>
        <Button onClick={close}>Cancel</Button>
      </Actions>
    </Form>
  );
}

export function UseAgain({ kpn }: { kpn: string }) {
  return (
    <ActionDialog
      trigger={<Button>Use again</Button>}
      title={`Use ${kpn} again?`}
      button="Use again"
      send={(reason) =>
        read(
          api.POST("/api/v1/parts/{kpn}/use-again", {
            params: { path: { kpn } },
            body: { reason },
          }),
        )
      }
    />
  );
}
