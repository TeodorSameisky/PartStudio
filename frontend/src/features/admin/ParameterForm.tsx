import { api, type ParameterData, type ParameterDetail, read } from "@/api";
import { parameterKinds } from "@/labels";
import { Actions, Button } from "@/ui/Button";
import { CheckField, optionsOf, SelectField, TextArea, TextField } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";

/** A property that every part of a category has, such as the resistance. */
export function ParameterForm({
  code,
  parameter,
  close,
}: {
  code: string;
  parameter?: ParameterDetail;
  close: () => void;
}) {
  const fixed = parameter?.has_values ?? false;
  const form = useForm({
    initial: {
      name: parameter?.name ?? "",
      kind: parameter?.kind ?? "number",
      unit: parameter?.unit ?? "",
      choices: parameter?.choices.join("\n") ?? "",
      required: parameter?.required ?? false,
      active: parameter?.active ?? true,
      position: parameter ? String(parameter.position) : "",
    },
    send: ({ choices, position, unit, ...rest }) => {
      const body: ParameterData = {
        ...rest,
        unit: rest.kind === "number" ? unit : "",
        choices: rest.kind === "choice" ? choices.split("\n").filter((one) => one.trim()) : [],
        position: position.trim() ? Number(position) : null,
      };
      return parameter
        ? read(
            api.PUT("/api/v1/parameters/{parameter_id}", {
              params: { path: { parameter_id: parameter.id } },
              body,
            }),
          )
        : read(
            api.POST("/api/v1/categories/{code}/parameters", { params: { path: { code } }, body }),
          );
    },
    done: close,
  });
  const { kind } = form.values;
  return (
    <Form form={form} guard={false}>
      <TextField {...form.field("name")} label="Name" />
      {fixed ? (
        <p>
          {parameterKinds[kind]}
          {form.values.unit && `, in ${form.values.unit}`}. Parts already have values, so this
          cannot be changed.
        </p>
      ) : (
        <>
          <SelectField {...form.field("kind")} label="Kind" options={optionsOf(parameterKinds)} />
          {kind === "number" && (
            <TextField
              {...form.field("unit")}
              label="Unit"
              hint="Without a prefix: Ω, F, V. Then 4k7 and 100n can be entered."
              optional
              short
            />
          )}
        </>
      )}
      {kind === "choice" && (
        <TextArea {...form.field("choices")} label="Choices" hint="One on each line" rows={6} />
      )}
      <TextField
        {...form.field("position")}
        label="Position"
        hint="Smaller numbers come first."
        numeric
        optional
        short
      />
      <CheckField {...form.field("required")} label="Every part needs a value" />
      {parameter && (
        <CheckField
          {...form.field("active")}
          label="In use"
          hint="Values that parts already have are kept."
        />
      )}
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          Save
        </Button>
        <Button onClick={close}>Cancel</Button>
      </Actions>
    </Form>
  );
}
