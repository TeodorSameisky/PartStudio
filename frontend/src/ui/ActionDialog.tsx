import type { ReactElement, ReactNode } from "react";
import { Actions, Button } from "./Button";
import { Dialog } from "./Dialog";
import { TextArea } from "./Field";
import { Form, FormError, useForm } from "./Form";

interface ActionProps {
  trigger: ReactElement;
  title: string;
  text?: ReactNode;
  /** The word on the button that does it. */
  button: string;
  bad?: boolean;
  /** Asks for a reason that the history shows. Without it, the dialog only asks for a yes. */
  reason?: { label?: string; hint?: string; optional?: boolean } | false;
  send: (reason: string) => Promise<unknown>;
  done?: () => void;
}

/** Asks before something is changed, with a reason where the history needs one. */
export function ActionDialog({ trigger, title, text, ...rest }: ActionProps) {
  return (
    <Dialog trigger={trigger} title={title} text={text}>
      {(close) => <ActionForm {...rest} close={close} />}
    </Dialog>
  );
}

function ActionForm({
  button,
  bad = false,
  reason = {},
  send,
  done,
  close,
}: Omit<ActionProps, "trigger" | "title" | "text"> & { close: () => void }) {
  const form = useForm({
    initial: { reason: "" },
    send: (values) => send(values.reason),
    done: () => {
      close();
      done?.();
    },
  });
  return (
    <Form form={form} guard={false}>
      {reason && (
        <TextArea
          {...form.field("reason")}
          // The steps of an approval call it "text".
          error={form.errorOf("reason") ?? form.errorOf("text")}
          label={reason.label ?? "Reason"}
          hint={reason.hint}
          optional={reason.optional ?? false}
          rows={2}
          autoFocus
        />
      )}
      <FormError form={form} shown={reason ? ["text"] : []} />
      <Actions>
        <Button type="submit" look={bad ? "bad" : "main"} busy={form.busy}>
          {button}
        </Button>
        <Button onClick={close}>Cancel</Button>
      </Actions>
    </Form>
  );
}
