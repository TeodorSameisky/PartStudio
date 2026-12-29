import { useQuery } from "@tanstack/react-query";
import { Plus, X } from "lucide-react";
import { useId, useState } from "react";
import { api, type Currency, type NewOffer, type OfferKind, read } from "@/api";
import { useSession } from "@/app/session";
import { suppliersQuery } from "@/features/shared/queries";
import { isoDay } from "@/format";
import { currencies, offerKinds } from "@/labels";
import { Actions, Button, IconButton } from "@/ui/Button";
import { type Bound, optionsOf, SelectField, TextField } from "@/ui/Field";
import fields from "@/ui/Field.module.css";
import { Form, FormError, FormRow, type FormState, useForm } from "@/ui/Form";
import { Suggest } from "@/ui/Suggest";
import styles from "./Prices.module.css";

export interface OfferValues {
  supplier: string;
  currency: Currency;
  kind: OfferKind;
  reference: string;
  offered_on: string;
  valid_until: string;
  per: string;
}

export function newOffer(kind: OfferKind, currency: string): OfferValues {
  return {
    supplier: "",
    currency: currency as Currency,
    kind,
    reference: "",
    offered_on: isoDay(),
    valid_until: "",
    per: "1",
  };
}

export function SupplierField(field: Bound<string>) {
  const [typed, setTyped] = useState("");
  const { data: suppliers } = useQuery(suppliersQuery);
  const fits = (name: string) => name.toLowerCase().includes(typed.toLowerCase());
  return (
    <Suggest
      {...field}
      label="Supplier"
      onSearch={setTyped}
      items={suppliers?.filter(fits)}
      itemKey={(name) => name}
      itemText={(name) => name}
    />
  );
}

/** What an offer for one item and a whole price list have in common. */
export function OfferFields({ form }: { form: FormState<OfferValues> }) {
  return (
    <>
      <FormRow>
        <SupplierField {...form.field("supplier")} />
        <TextField {...form.field("reference")} label="Offer number" optional />
      </FormRow>
      <SelectField {...form.field("kind")} label="Source" options={optionsOf(offerKinds)} />
      <FormRow>
        <TextField {...form.field("offered_on")} label="Date of the offer" type="date" />
        <TextField {...form.field("valid_until")} label="Valid until" type="date" optional />
      </FormRow>
      <FormRow>
        <SelectField {...form.field("currency")} label="Currency" options={optionsOf(currencies)} />
        <TextField {...form.field("per")} label="Prices are for how many pieces" numeric />
      </FormRow>
    </>
  );
}

interface PriceStep {
  quantity: string;
  price: string;
}

export function OfferForm({
  of,
  id,
  close,
}: {
  of: "part" | "mpn";
  id: string;
  close: () => void;
}) {
  const { currency } = useSession();
  const form = useForm({
    initial: {
      ...newOffer(of === "part" ? "ems" : "offer", currency),
      prices: [{ quantity: "1", price: "" }] as PriceStep[],
    },
    send: ({ per, valid_until, prices, ...rest }) => {
      const body: NewOffer = {
        ...rest,
        valid_until: valid_until || null,
        per: Number(per) || 0,
        prices: prices
          .filter((step) => step.price.trim() || step.quantity.trim())
          .map((step) => ({ quantity: Number(step.quantity) || 0, price: step.price })),
      };
      return of === "part"
        ? read(api.POST("/api/v1/parts/{kpn}/offers", { params: { path: { kpn: id } }, body }))
        : read(
            api.POST("/api/v1/mpns/{mpn_id}/offers", { params: { path: { mpn_id: id } }, body }),
          );
    },
    done: close,
  });
  const { prices } = form.values;
  const change = (index: number, changes: Partial<PriceStep>) =>
    form.set({
      prices: prices.map((step, at) => (at === index ? { ...step, ...changes } : step)),
    });

  return (
    <Form form={form} guard={false}>
      <OfferFields form={form} />
      <PriceSteps
        steps={prices}
        error={form.errorOf("prices")}
        onChange={change}
        onAdd={() => form.set({ prices: [...prices, { quantity: "", price: "" }] })}
        onRemove={(index) => form.set({ prices: prices.filter((_, at) => at !== index) })}
      />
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

function PriceSteps({
  steps,
  error,
  onChange,
  onAdd,
  onRemove,
}: {
  steps: PriceStep[];
  error: string | undefined;
  onChange: (index: number, changes: Partial<PriceStep>) => void;
  onAdd: () => void;
  onRemove: (index: number) => void;
}) {
  const id = useId();
  return (
    <fieldset className={styles.steps} aria-describedby={error ? id : undefined}>
      <legend className={fields.label}>Prices</legend>
      <div className={styles.step} aria-hidden>
        <span className={styles.head}>From quantity</span>
        <span className={styles.head}>Price</span>
      </div>
      {steps.map((step, index) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: a row has nothing else that names it
        <div key={index} className={styles.step}>
          <input
            className={fields.input}
            aria-label={`From quantity, row ${index + 1}`}
            inputMode="numeric"
            value={step.quantity}
            onChange={(event) => onChange(index, { quantity: event.target.value })}
          />
          <input
            className={fields.input}
            aria-label={`Price, row ${index + 1}`}
            aria-invalid={Boolean(error)}
            inputMode="decimal"
            value={step.price}
            onChange={(event) => onChange(index, { price: event.target.value })}
          />
          {steps.length > 1 && (
            <IconButton
              icon={X}
              label={`Remove row ${index + 1}`}
              hint="Remove"
              onClick={() => onRemove(index)}
            />
          )}
        </div>
      ))}
      {error && (
        <p id={id} className={fields.error}>
          {error}
        </p>
      )}
      <div>
        <Button look="quiet" onClick={onAdd}>
          <Plus size={14} aria-hidden /> Add a price
        </Button>
      </div>
    </fieldset>
  );
}
