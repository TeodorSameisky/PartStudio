import type { MpnStatus, NewStatusCheck } from "@/api";
import { mpnStatuses } from "@/labels";
import { optionsOf, SelectField, TextField } from "@/ui/Field";
import { FormRow, type FormState } from "@/ui/Form";

export interface CheckValues {
  status: MpnStatus;
  source: string;
  last_buy_date: string;
}

export const noCheck: CheckValues = { status: "unknown", source: "", last_buy_date: "" };

export function checkFrom({ status, source, last_buy_date }: CheckValues): NewStatusCheck {
  return { status, source, last_buy_date: last_buy_date || null };
}

/** Whether an MPN can still be bought, and where somebody read that. */
export function CheckFields({ form }: { form: FormState<CheckValues> }) {
  const { status } = form.values;
  return (
    <FormRow>
      <SelectField {...form.field("status")} label="Status" options={optionsOf(mpnStatuses)} />
      {status === "last_buy" && (
        <TextField {...form.field("last_buy_date")} label="Last order date" type="date" />
      )}
      {status !== "unknown" && (
        <TextField
          {...form.field("source")}
          label="Where did you check?"
          placeholder="For example the website of the manufacturer"
        />
      )}
    </FormRow>
  );
}
