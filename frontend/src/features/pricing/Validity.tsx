import { Link } from "@tanstack/react-router";
import type { OfferInfo, PriceBreak } from "@/api";
import { Sub } from "@/features/shared/Names";
import { count, formatDay, formatNumber, formatPrice } from "@/format";
import { Muted } from "@/ui/Feedback";
import { Status } from "@/ui/Status";
import styles from "./Prices.module.css";

type Period = Pick<OfferInfo, "valid_until" | "expired">;

/** Until when the prices of an offer hold. */
export function Validity({ offer, replaced = false }: { offer: Period; replaced?: boolean }) {
  if (replaced) return <Status tone="none">Replaced by a newer offer</Status>;
  if (!offer.valid_until) return "No end date";
  if (offer.expired) return <Status tone="wait">Expired {formatDay(offer.valid_until)}</Status>;
  return <>Until {formatDay(offer.valid_until)}</>;
}

export function SupplierLink({
  offer,
}: {
  offer: Pick<OfferInfo, "id" | "supplier" | "reference">;
}) {
  return (
    <>
      <Link to="/offers/$id" params={{ id: offer.id }}>
        {offer.supplier}
      </Link>
      {offer.reference && <Sub>{offer.reference}</Sub>}
    </>
  );
}

/** Prices for one piece from a quantity on. Long lists show the first steps. */
export function PriceBreaks({
  prices,
  currency,
  most = 4,
}: {
  prices: PriceBreak[];
  currency: string;
  most?: number;
}) {
  if (prices.length === 0) return <Muted>No price</Muted>;
  const rows = (some: PriceBreak[]) => (
    <ul className={styles.breaks}>
      {some.map((one) => (
        <li key={one.quantity}>
          <span>{formatNumber(one.quantity)}+</span> <span>{formatPrice(one.price, currency)}</span>
        </li>
      ))}
    </ul>
  );
  const rest = prices.slice(most);
  return (
    <>
      {rows(prices.slice(0, most))}
      {rest.length > 0 && (
        <details className={styles.more}>
          <summary>{count(rest.length, "more price")}</summary>
          {rows(rest)}
        </details>
      )}
    </>
  );
}
