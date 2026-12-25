import { Link, useNavigate } from "@tanstack/react-router";
import { api, asForm, asUpload, read } from "@/api";
import { useSession } from "@/app/session";
import { Actions, Button, ButtonLink } from "@/ui/Button";
import { ChoiceField, FileField } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";
import { notify } from "@/ui/Notices";
import { Page } from "@/ui/Page";
import { newOffer, OfferFields } from "./OfferForm";

type Decimal = "point" | "comma";

/** Many prices at once, from the file of an EMS or a supplier. */
export function PriceListNew() {
  const navigate = useNavigate();
  const { currency } = useSession();
  const form = useForm({
    initial: {
      file: null as File | null,
      ...newOffer("ems", currency),
      decimal: "point" as Decimal,
    },
    send: async ({ file, decimal, valid_until, per, ...rest }) => {
      if (!file) throw new Error("Choose a file first.");
      return read(
        api.POST("/api/v1/price-lists", {
          body: {
            ...rest,
            file: asUpload(file),
            valid_until: valid_until || null,
            per: Number(per) || 0,
            decimal_comma: decimal === "comma",
          },
          bodySerializer: asForm,
        }),
      );
    },
    done: ({ id, supplier }) => {
      notify(`The price list from ${supplier} was imported.`);
      navigate({ to: "/offers/$id", params: { id }, replace: true });
    },
  });
  return (
    <Page
      title="Import a price list"
      size="narrow"
      trail={[
        <Link key="sustaining" to="/sustaining">
          Sustaining
        </Link>,
      ]}
    >
      <Form form={form}>
        <FileField
          {...form.field("file")}
          label="Price list"
          hint="A CSV file with a column for the price and one for the part number (KPN) or the MPN. A column for the quantity is optional."
          accept=".csv,.txt,.tsv"
        />
        <OfferFields form={form} />
        <ChoiceField
          {...form.field("decimal")}
          label="How are prices written?"
          hint="If a price can be read in two ways, nothing is imported."
          options={[
            ["point", "1,234.56"],
            ["comma", "1.234,56"],
          ]}
        />
        <FormError form={form} />
        <Actions>
          <Button type="submit" look="main" busy={form.busy}>
            Import
          </Button>
          <ButtonLink to="/sustaining" look="quiet">
            Cancel
          </ButtonLink>
        </Actions>
      </Form>
    </Page>
  );
}
