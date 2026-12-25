import { keepPreviousData, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link, useRouter } from "@tanstack/react-router";
import { Trash2 } from "lucide-react";
import { api, type OfferDetail, type PricedItem, read } from "@/api";
import { MpnLink, PartLink } from "@/features/shared/Names";
import { count, formatNumber, formatPrice } from "@/format";
import { offerKinds } from "@/labels";
import { ActionDialog } from "@/ui/ActionDialog";
import { IconButton } from "@/ui/Button";
import { Loaded, Muted } from "@/ui/Feedback";
import { notify } from "@/ui/Notices";
import { Fact, Facts, Page, Section } from "@/ui/Page";
import { Pager } from "@/ui/Pager";
import { Person } from "@/ui/People";
import { type Column, Table } from "@/ui/Table";
import { Day } from "@/ui/Time";
import { priceQueries } from "./queries";
import { Validity } from "./Validity";

const route = getRouteApi("/offers/$id");

/** One offer or price list, with every price that came from it. */
export function OfferPage() {
  const { id } = route.useParams();
  const { page } = route.useSearch();
  const navigate = route.useNavigate();
  const { data: offer } = useSuspenseQuery(priceQueries.offer(id));
  const prices = useQuery({
    ...priceQueries.offerPrices(id, page),
    placeholderData: keepPreviousData,
  });
  const columns: Column<PricedItem>[] = [
    {
      key: "item",
      header: "For",
      main: true,
      cell: ({ kpn, mpn }) => (
        <>
          {kpn && <PartLink kpn={kpn} />}
          {mpn && (
            <>
              <MpnLink mpn={mpn} /> <Muted>{mpn.manufacturer}</Muted>
            </>
          )}
        </>
      ),
    },
    {
      key: "quantity",
      header: "From quantity",
      numeric: true,
      cell: (price) => formatNumber(price.quantity),
    },
    {
      key: "price",
      header: "Price for one",
      numeric: true,
      cell: (price) => formatPrice(price.price, offer.currency),
    },
  ];
  return (
    <Page
      title={`${offer.file_name ? "Price list" : "Offer"} from ${offer.supplier}`}
      trail={[
        <Link key="sustaining" to="/sustaining">
          Sustaining
        </Link>,
      ]}
      tools={offer.can_remove && <Remove offer={offer} />}
    >
      <Section title="Details">
        <Facts>
          <Fact name="Source">{offerKinds[offer.kind]}</Fact>
          {offer.reference && <Fact name="Offer number">{offer.reference}</Fact>}
          <Fact name="Date">
            <Day at={offer.offered_on} />
          </Fact>
          <Fact name="Validity">
            <Validity offer={offer} />
          </Fact>
          {offer.file_name && (
            <Fact name="File">
              <a href={`/api/v1/offers/${id}/file`} download>
                {offer.file_name}
              </a>
            </Fact>
          )}
          <Fact name="Entered by">
            <Person person={offer.created_by} />
          </Fact>
        </Facts>
      </Section>
      {offer.skipped.length > 0 && (
        <Section
          title="Rows that were not stored"
          note={`${count(offer.skipped.length, "row")} of the file did not fit.`}
        >
          <ul>
            {offer.skipped.map((text) => (
              <li key={text}>{text}</li>
            ))}
          </ul>
        </Section>
      )}
      <Section title="Prices">
        <Loaded query={prices}>
          {(data) => (
            <>
              <Table
                label="Prices"
                columns={columns}
                rows={data.items}
                rowKey={(price) => `${price.kpn} ${price.mpn?.id} ${price.quantity}`}
                busy={prices.isPlaceholderData}
              />
              <Pager
                page={data.page}
                pageSize={data.page_size}
                total={data.total}
                one="price"
                onPage={(next) => navigate({ search: { page: next } })}
              />
            </>
          )}
        </Loaded>
      </Section>
    </Page>
  );
}

function Remove({ offer }: { offer: OfferDetail }) {
  const router = useRouter();
  return (
    <ActionDialog
      trigger={<IconButton icon={Trash2} label="Remove" />}
      title={`Remove the offer from ${offer.supplier}?`}
      text="For offers entered by mistake. A newer offer from the same supplier replaces this one by itself."
      button="Remove"
      bad
      send={(reason) =>
        read(
          api.POST("/api/v1/offers/{offer_id}/remove", {
            params: { path: { offer_id: offer.id } },
            body: { reason },
          }),
        )
      }
      done={() => {
        notify(`The offer from ${offer.supplier} was removed.`);
        // People come here from a part, an MPN or a cost, and want to go on there.
        if (router.history.canGoBack()) router.history.back();
        else router.navigate({ to: "/sustaining" });
      }}
    />
  );
}
