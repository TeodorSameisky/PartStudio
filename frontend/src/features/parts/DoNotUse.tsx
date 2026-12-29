import { useQuery } from "@tanstack/react-query";
import { type ReactElement, useState } from "react";
import { api, type PartDetail, read } from "@/api";
import { Sub } from "@/features/shared/Names";
import { ActionDialog } from "@/ui/ActionDialog";
import { Actions, Button } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { TextArea } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";
import { Suggest } from "@/ui/Suggest";
import { partQueries } from "./queries";

/** Marks a part, so that everybody who has it on a BOM sees that they should replace it. */
export function DoNotUse({ part, trigger }: { part: PartDetail; trigger: ReactElement }) {
  return (
    <Dialog
      trigger={trigger}
      title={`Do not use ${part.kpn} any more?`}
      text="Every BOM with this part shows a warning. What is already released stays as it is."
    >
      {(close) => <DoNotUseForm part={part} close={close} />}
    </Dialog>
  );
}

function DoNotUseForm({ part, close }: { part: PartDetail; close: () => void }) {
  const { kpn, category } = part;
  const form = useForm({
    initial: { replaced_by: "", reason: "" },
    send: (body) =>
      read(api.POST("/api/v1/parts/{kpn}/do-not-use", { params: { path: { kpn } }, body })),
    done: close,
  });
  const [typed, setTyped] = useState("");
  // As long as nobody looks for another, a part of the same category is the most likely one.
  const { data } = useQuery(partQueries.list(typed ? { q: typed } : { category }));
  const others = data?.items.filter((one) => one.kpn !== kpn && !one.do_not_use);
  const nothing = typed ? "No other part matches." : "This category has no other part.";

  return (
    <Form form={form} guard={false}>
      <Suggest
        {...form.field("replaced_by")}
        label="Replaced by"
        optional
        placeholder="Part number or description"
        onSearch={setTyped}
        items={others}
        itemKey={(one) => one.kpn}
        itemText={(one) => one.kpn}
        show={(one) => (
          <>
            {one.kpn} <Sub>{one.description}</Sub>
          </>
        )}
        note={others?.length === 0 ? nothing : undefined}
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
