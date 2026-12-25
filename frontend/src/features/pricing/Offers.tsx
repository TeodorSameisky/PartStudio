import { useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import type { OfferRow } from "@/api";
import { useMay } from "@/app/session";
import { IconButton } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { Loaded } from "@/ui/Feedback";
import { Section } from "@/ui/Page";
import { type Column, Table } from "@/ui/Table";
import { Day } from "@/ui/Time";
import { OfferForm } from "./OfferForm";
import { priceQueries } from "./queries";
import { PriceBreaks, SupplierLink, Validity } from "./Validity";

const columns: Column<OfferRow>[] = [
  {
    key: "supplier",
    header: "Supplier",
    main: true,
    cell: (offer) => <SupplierLink offer={offer} />,
  },
  {
    key: "kind",
    header: "Source",
    cell: (offer) => (offer.kind === "ems" ? "EMS price" : "Offer"),
  },
  {
    key: "prices",
    header: "Prices",
    cell: (offer) => <PriceBreaks prices={offer.prices} currency={offer.currency} />,
  },
  { key: "date", header: "Date", tight: true, cell: (offer) => <Day at={offer.offered_on} /> },
  {
    key: "valid",
    header: "Validity",
    cell: (offer) => <Validity offer={offer} replaced={offer.replaced} />,
  },
];

/** What suppliers offered for one MPN or, without naming an MPN, for a part. */
export function Offers({ of, id, name }: { of: "part" | "mpn"; id: string; name: string }) {
  const may = useMay();
  const found = useQuery(priceQueries.offers(of, id));
  return (
    <Section
      title="Offers"
      tools={
        may("cost.edit") && (
          <Dialog
            trigger={<IconButton icon={Plus} label="Enter an offer" />}
            title={`Offer for ${name}`}
          >
            {(close) => <OfferForm of={of} id={id} close={close} />}
          </Dialog>
        )
      }
    >
      <Loaded query={found}>
        {(offers) => (
          <Table
            label="Offers"
            columns={columns}
            rows={offers}
            rowKey={(offer) => offer.id}
            empty="No offers."
          />
        )}
      </Loaded>
    </Section>
  );
}
