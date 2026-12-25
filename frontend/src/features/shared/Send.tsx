/** Sending something for approval directly from the form that changes it. */
import { useQuery } from "@tanstack/react-query";
import type { SendForApproval } from "@/api";
import { reviewQueries } from "@/features/reviews/queries";
import { SelectField, TextField } from "@/ui/Field";
import { FormRow, type FormState } from "@/ui/Form";

export interface SendValues {
  to: string;
  message: string;
}

export const everyone: SendValues = { to: "", message: "" };

/** The value of the button that saves and sends. The other one only saves. */
export const SEND = "send";

export function sendFrom(values: SendValues, button: string): SendForApproval | null {
  if (button !== SEND) return null;
  return { to: values.to || null, text: values.message };
}

/** Who should approve it. Without a choice, everyone who can approve sees it. */
export function SendFields({ kind, form }: { kind: string; form: FormState<SendValues> }) {
  const { data } = useQuery(reviewQueries.candidates(kind));
  const people = (data?.approvers ?? []).map((one) => [one.id, one.name] as const);
  return (
    <FormRow>
      <SelectField
        {...form.field("to")}
        label="Send to"
        options={[["", "Everyone who can approve"], ...people]}
      />
      <TextField {...form.field("message")} label="Message" optional />
    </FormRow>
  );
}
