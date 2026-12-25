import { useQuery } from "@tanstack/react-query";
import { Plus, X } from "lucide-react";
import {
  api,
  type BoardCost,
  type Currency,
  type PcbRevisionDetail,
  type PurchaseRow,
  read,
} from "@/api";
import { useMay, useSession } from "@/app/session";
import { Sub } from "@/features/shared/Names";
import { suppliersQuery } from "@/features/shared/queries";
import { count, formatMoney, formatNumber, formatPrice, isoDay } from "@/format";
import { ActionDialog } from "@/ui/ActionDialog";
import { Actions, Button, IconButton } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { Muted } from "@/ui/Feedback";
import { SelectField, TextField } from "@/ui/Field";
import { Form, FormError, FormRow, useForm } from "@/ui/Form";
import { Section } from "@/ui/Page";
import { type Column, Table } from "@/ui/Table";
import { Day } from "@/ui/Time";
import { currencies } from "./OfferForm";

/** What was paid for assembled boards, beside what their parts cost today. */
export function Purchases({
  answer,
  revision,
}: {
  answer: BoardCost;
  revision: PcbRevisionDetail;
}) {
  const may = useMay();
  const { purchases, cost } = answer;
  const columns: (Column<PurchaseRow> | false)[] = [
    {
      key: "order",
      header: "Order",
      main: true,
      cell: (one) => (
        <>
          {one.supplier}
          <Sub>
            <Day at={one.ordered_on} />
            {one.reference && `, ${one.reference}`}
          </Sub>
        </>
      ),
    },
    {
      key: "quantity",
      header: "Boards",
      numeric: true,
      cell: (one) => formatNumber(one.quantity),
    },
    {
      key: "price",
      header: "Paid for one",
      numeric: true,
      cell: (one) => formatPrice(one.price, one.currency),
    },
    {
      key: "parts",
      header: "Parts today",
      numeric: true,
      cell: (one) => (
        <>
          {formatMoney(one.parts, cost.currency)}
          {one.missing > 0 && <Sub>{count(one.missing, "line")} without a price</Sub>}
        </>
      ),
    },
    {
      key: "difference",
      header: "Difference",
      numeric: true,
      cell: (one) =>
        one.difference !== null ? (
          formatMoney(one.difference, cost.currency)
        ) : (
          <Muted>{one.missing > 0 ? "Needs all prices" : "No exchange rate"}</Muted>
        ),
    },
    may("cost.edit") && {
      key: "actions",
      header: "Actions",
      actions: true,
      cell: (one) => <Remove purchase={one} />,
    },
  ];
  return (
    <Section
      title="Really paid for assembled boards"
      note={
        purchases.length > 0 &&
        "The difference covers the bare PCB, assembly, testing and the margin of the EMS. Parts are calculated with today’s prices for the ordered number of boards."
      }
      tools={
        answer.can_add_purchase && (
          <Dialog
            trigger={<IconButton icon={Plus} label="Enter a purchase" />}
            title={`Purchase of ${revision.pcb.name} revision ${revision.name}`}
          >
            {(close) => <PurchaseForm id={revision.id} close={close} />}
          </Dialog>
        )
      }
    >
      <Table
        label="Really paid for assembled boards"
        columns={columns}
        rows={purchases}
        rowKey={(one) => one.id}
        empty={
          revision.state === "approved"
            ? "No purchase was entered yet."
            : "Purchases can be entered after the release of this revision."
        }
      />
    </Section>
  );
}

function Remove({ purchase }: { purchase: PurchaseRow }) {
  return (
    <ActionDialog
      trigger={
        <IconButton
          icon={X}
          label={`Remove the purchase from ${purchase.supplier}`}
          hint="Remove"
        />
      }
      title={`Remove the purchase from ${purchase.supplier}?`}
      button="Remove"
      bad
      send={(reason) =>
        read(
          api.POST("/api/v1/purchases/{purchase_id}/remove", {
            params: { path: { purchase_id: purchase.id } },
            body: { reason },
          }),
        )
      }
    />
  );
}

function PurchaseForm({ id, close }: { id: string; close: () => void }) {
  const { currency } = useSession();
  const { data: suppliers } = useQuery(suppliersQuery);
  const form = useForm({
    initial: {
      supplier: "",
      reference: "",
      ordered_on: isoDay(),
      quantity: "",
      price: "",
      currency: currency as Currency,
    },
    send: ({ quantity, price, ...rest }) =>
      read(
        api.POST("/api/v1/pcb-revisions/{revision_id}/purchases", {
          params: { path: { revision_id: id } },
          // People also write "12,50".
          body: { ...rest, quantity: Number(quantity) || 0, price: price.trim().replace(",", ".") },
        }),
      ),
    done: close,
  });
  return (
    <Form form={form} guard={false}>
      <FormRow>
        <TextField {...form.field("supplier")} label="Supplier" suggestions={suppliers ?? []} />
        <TextField {...form.field("reference")} label="Order number" optional />
      </FormRow>
      <FormRow>
        <TextField {...form.field("ordered_on")} label="Date of the order" type="date" />
        <TextField {...form.field("quantity")} label="Number of boards" numeric />
      </FormRow>
      <FormRow>
        <TextField {...form.field("price")} label="Paid for one board" numeric />
        <SelectField
          {...form.field("currency")}
          label="Currency"
          options={currencies.map((code) => [code, code])}
        />
      </FormRow>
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
