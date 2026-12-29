/** What a product contains: adding boards and parts, and changing how many. */
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, type NamedRef, type ProductDetail, read } from "@/api";
import { Sub } from "@/features/shared/Names";
import { Actions, Button } from "@/ui/Button";
import { Loaded } from "@/ui/Feedback";
import { SelectField, TextArea, TextField } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";
import { Suggest } from "@/ui/Suggest";
import { productQueries } from "./queries";

interface FormProps {
  product: ProductDetail;
  close: () => void;
}

export function AddBoard({ product, close }: FormProps) {
  const free = useQuery(productQueries.freePcbs(product.id));
  return (
    <Loaded query={free}>
      {(pcbs) =>
        pcbs.length > 0 ? (
          <BoardForm product={product} pcbs={pcbs} close={close} />
        ) : (
          <p>
            Every PCB is already in this product. A new PCB can be added after it got its first
            revision.
          </p>
        )
      }
    </Loaded>
  );
}

function BoardForm({ product, pcbs, close }: FormProps & { pcbs: NamedRef[] }) {
  const form = useForm({
    initial: { pcb_id: "", quantity: "1", reason: "" },
    send: ({ quantity, ...rest }) =>
      read(
        api.POST("/api/v1/products/{product_id}/pcbs", {
          params: { path: { product_id: product.id } },
          body: { ...rest, quantity: Number(quantity) || 0 },
        }),
      ),
    done: close,
  });
  return (
    <Form form={form} guard={false}>
      <SelectField
        {...form.field("pcb_id")}
        label="PCB"
        prompt="Choose a PCB"
        options={pcbs.map((pcb) => [pcb.id, pcb.name] as const)}
      />
      <TextField {...form.field("quantity")} label="How many in one product" numeric short />
      <TextArea {...form.field("reason")} label="Reason" rows={2} optional />
      <FormError form={form} />
      <FormButtons button="Add" busy={form.busy} close={close} />
    </Form>
  );
}

export function AddPart({ product, close }: FormProps) {
  const form = useForm({
    initial: { kpn: "", quantity: "1", reason: "" },
    send: (body) =>
      read(
        api.POST("/api/v1/products/{product_id}/parts", {
          params: { path: { product_id: product.id } },
          body,
        }),
      ),
    done: close,
  });
  const [typed, setTyped] = useState("");
  const { data: parts } = useQuery(productQueries.partSuggestions(product.id, typed));
  const nothing = typed ? "No other part matches." : "There is no other part.";
  return (
    <Form form={form} guard={false}>
      <Suggest
        {...form.field("kpn")}
        label="Part number"
        hint="Type a number or words from the description"
        autoFocus
        onSearch={setTyped}
        items={parts}
        itemKey={(part) => part.kpn}
        itemText={(part) => part.kpn}
        show={(part) => (
          <>
            {part.kpn}
            <Sub>{part.description}</Sub>
          </>
        )}
        note={parts?.length === 0 ? nothing : undefined}
      />
      <TextField {...form.field("quantity")} label="How many in one product" numeric short />
      <TextArea {...form.field("reason")} label="Reason" rows={2} optional />
      <FormError form={form} />
      <FormButtons button="Add" busy={form.busy} close={close} />
    </Form>
  );
}

export function QuantityForm({
  quantity,
  send,
  close,
}: {
  quantity: string;
  send: (values: { quantity: string; reason: string }) => Promise<unknown>;
  close: () => void;
}) {
  const form = useForm({ initial: { quantity, reason: "" }, send, done: close });
  return (
    <Form form={form} guard={false}>
      <TextField
        {...form.field("quantity")}
        label="How many in one product"
        numeric
        short
        autoFocus
      />
      <TextArea {...form.field("reason")} label="Reason" rows={2} />
      <FormError form={form} />
      <FormButtons button="Save" busy={form.busy} close={close} />
    </Form>
  );
}

function FormButtons({
  button,
  busy,
  close,
}: {
  button: string;
  busy: boolean;
  close: () => void;
}) {
  return (
    <Actions>
      <Button type="submit" look="main" busy={busy}>
        {button}
      </Button>
      <Button onClick={close}>Cancel</Button>
    </Actions>
  );
}
