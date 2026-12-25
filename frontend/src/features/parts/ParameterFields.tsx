import type { CategoryInfo, ParameterInfo } from "@/api";
import { SelectField, TextField } from "@/ui/Field";
import type { FormState } from "@/ui/Form";

export interface PartValues {
  description: string;
  notes: string;
  /** The text for every parameter, by its ID. */
  values: Record<string, string>;
}

interface Shown {
  parameter: ParameterInfo;
  /** What the approved revision says, if a draft says something else. */
  approved?: string | null;
}

/** One field for every parameter of the category. */
export function ParameterFields({
  parameters,
  form,
}: {
  parameters: Shown[];
  form: FormState<PartValues>;
}) {
  const { values } = form.values;
  return parameters.map(({ parameter, approved }) => {
    const name = `values.${parameter.id}`;
    const bound = {
      name,
      value: values[parameter.id] ?? "",
      onChange: (text: string) => {
        form.set({ values: { ...values, [parameter.id]: text } }, name);
      },
      error: form.errorOf(name),
      label: parameter.unit ? `${parameter.name} (${parameter.unit})` : parameter.name,
      hint: approvedHint(approved),
      optional: !parameter.required,
    };
    if (parameter.kind !== "choice") {
      return <TextField key={parameter.id} {...bound} numeric={parameter.kind === "number"} />;
    }
    // A choice that was removed from the category stays on the parts that have it.
    const { choices } = parameter;
    const all = choices.includes(bound.value) || !bound.value ? choices : [...choices, bound.value];
    return (
      <SelectField
        key={parameter.id}
        {...bound}
        prompt="Not set"
        options={all.map((one) => [one, one] as const)}
      />
    );
  });
}

/** Only the parameters of the chosen category. Text for another one stays in the form. */
export function valuesFor(
  category: CategoryInfo | undefined,
  values: Record<string, string>,
): Record<string, string> {
  return Object.fromEntries((category?.parameters ?? []).map(({ id }) => [id, values[id] ?? ""]));
}

/** The approved text beside a field whose draft says something else. */
export function approvedHint(text: string | null | undefined): string | undefined {
  return text === null || text === undefined ? undefined : `Approved: ${text || "not set"}`;
}
