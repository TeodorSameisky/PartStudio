import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { RefreshCw } from "lucide-react";
import { useEffect } from "react";
import {
  api,
  type DistributorAnswer,
  type DistributorArticle,
  type MpnDetail,
  type DistributorPrices as Prices,
  read,
} from "@/api";
import { useMay } from "@/app/session";
import { Sub } from "@/features/shared/Names";
import { formatNumber, listed } from "@/format";
import { ActionDialog } from "@/ui/ActionDialog";
import { Button, IconButton } from "@/ui/Button";
import { ErrorText, Loaded, Loading, Muted } from "@/ui/Feedback";
import { Section } from "@/ui/Page";
import { type Column, Table } from "@/ui/Table";
import { Moment } from "@/ui/Time";
import { priceQueries } from "./queries";
import { PriceBreaks } from "./Validity";

/**
 * Prices and stock from distributors. The page shows what is kept from earlier at once, and only
 * then asks the distributors that are missing, because their answers can take seconds.
 */
export function DistributorPrices({ mpn }: { mpn: MpnDetail }) {
  const query = priceQueries.distributors(mpn.id);
  const found = useQuery(query);
  const client = useQueryClient();
  const { mutate, isPending, isIdle, error } = useMutation({
    mutationFn: (ask: "missing" | "all") =>
      read(
        api.POST("/api/v1/mpns/{mpn_id}/distributor-prices", {
          params: { path: { mpn_id: mpn.id }, query: { ask } },
        }),
      ),
    onSuccess: (answer) => client.setQueryData(query.queryKey, answer),
  });

  // Asked once for a page. A distributor that does not answer must not be asked in a loop.
  const missing = found.data?.missing ?? false;
  useEffect(() => {
    if (missing && isIdle) mutate("missing");
  }, [missing, isIdle, mutate]);

  return (
    <Section
      title="Distributor prices"
      tools={
        found.data &&
        found.data.answers.length > 0 && (
          <IconButton
            icon={RefreshCw}
            label="Ask the distributors again"
            disabled={isPending}
            onClick={() => mutate("all")}
          />
        )
      }
    >
      <Loaded query={found}>
        {(prices) => (
          <>
            {isPending && <Loading>Asking the distributors…</Loading>}
            <ErrorText error={error} />
            <Answers mpn={mpn} prices={prices} asking={isPending} />
          </>
        )}
      </Loaded>
    </Section>
  );
}

function Answers({ mpn, prices, asking }: { mpn: MpnDetail; prices: Prices; asking: boolean }) {
  const { answers, turned_off } = prices;
  return (
    <>
      {answers.length === 0 && turned_off.length === 0 && (
        <Muted>No distributor is connected.</Muted>
      )}
      {answers.map((answer) => (
        <Answer key={answer.distributor} mpn={mpn} answer={answer} asking={asking} />
      ))}
      {turned_off.length > 0 && (
        <p>
          <Muted>
            {listed(turned_off)} {turned_off.length === 1 ? "is" : "are"} turned off.{" "}
            <Link to="/admin/price-providers">Open the settings</Link>
          </Muted>
        </p>
      )}
    </>
  );
}

function Answer({
  mpn,
  answer,
  asking,
}: {
  mpn: MpnDetail;
  answer: DistributorAnswer;
  asking: boolean;
}) {
  const { distributor, fetched_at, error, articles } = answer;
  if (!fetched_at && !error) {
    return asking ? null : <Muted>{distributor} was not asked yet.</Muted>;
  }
  return (
    <div style={{ marginBlockEnd: "1.25rem" }}>
      <h3>
        {distributor}
        {fetched_at && (
          <Sub>
            <Moment at={fetched_at} />
          </Sub>
        )}
      </h3>
      {error && <ErrorText error={new Error(error)} />}
      {!error && articles.length === 0 && <Muted>Does not offer this MPN.</Muted>}
      {articles.length > 0 && (
        <Table
          label={`Prices of ${distributor}`}
          columns={columnsFor(mpn)}
          rows={articles}
          rowKey={(article) => `${article.sku} ${article.packaging} ${article.seller}`}
        />
      )}
    </div>
  );
}

function columnsFor(mpn: MpnDetail): Column<DistributorArticle>[] {
  return [
    {
      key: "sku",
      header: "Order number",
      main: true,
      cell: (article) => (
        <>
          {article.url ? (
            <a href={article.url} target="_blank" rel="noreferrer">
              {article.sku || mpn.mpn}
            </a>
          ) : (
            article.sku
          )}
          {article.packaging && <Sub>{article.packaging}</Sub>}
          {article.maker && <OtherMaker mpn={mpn} maker={article.maker} />}
        </>
      ),
    },
    { key: "seller", header: "Sold by", cell: (article) => article.seller },
    {
      key: "stock",
      header: "Stock",
      numeric: true,
      cell: (article) =>
        article.stock === null ? <Muted>Unknown</Muted> : formatNumber(article.stock),
    },
    {
      key: "prices",
      header: "Prices",
      cell: (article) => (
        <PriceBreaks prices={article.prices} currency={article.currency} most={3} />
      ),
    },
  ];
}

/** Distributors spell manufacturers in their own way. One click teaches PartStudio the name. */
function OtherMaker({ mpn, maker }: { mpn: MpnDetail; maker: string }) {
  const may = useMay();
  return (
    <Sub>
      Made by {maker}.{" "}
      {may("source.draft") && (
        <ActionDialog
          trigger={<Button look="text">Same as {mpn.manufacturer}</Button>}
          title={`Is ${maker} the same as ${mpn.manufacturer}?`}
          text={`“${maker}” becomes another spelling of ${mpn.manufacturer}, for all MPNs.`}
          button="Yes, the same"
          reason={false}
          send={() =>
            read(
              api.PUT("/api/v1/manufacturers/{manufacturer_id}", {
                params: { path: { manufacturer_id: mpn.manufacturer_id } },
                body: {
                  name: mpn.manufacturer,
                  add: maker,
                  reason: `Name used by a distributor for ${mpn.mpn}`,
                },
              }),
            )
          }
        />
      )}
    </Sub>
  );
}
