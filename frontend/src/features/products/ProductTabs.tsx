/** Health, cost and history of a product: tabs that load only when somebody opens them. */
import { keepPreviousData, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi } from "@tanstack/react-router";
import type { ProductCost as Answer, LastPurchase } from "@/api";
import { CostFilters, PartsCostView } from "@/features/pricing/Cost";
import { priceQueries } from "@/features/pricing/queries";
import { HealthView } from "@/features/shared/Health";
import { History } from "@/features/shared/History";
import { PcbLink, RevisionLink, Sub } from "@/features/shared/Names";
import { formatMoney, formatPrice } from "@/format";
import { Loaded, Muted } from "@/ui/Feedback";
import { Section } from "@/ui/Page";
import { type Column, Table } from "@/ui/Table";
import { Day } from "@/ui/Time";
import { productQueries } from "./queries";

const healthRoute = getRouteApi("/products/$id/health");
const costRoute = getRouteApi("/products/$id/cost");
const historyRoute = getRouteApi("/products/$id/history");

export function ProductHealth() {
  const { id } = healthRoute.useParams();
  const { topic } = healthRoute.useSearch();
  const navigate = healthRoute.useNavigate();
  return (
    <Loaded query={useQuery(productQueries.health(id))}>
      {(health) => (
        <HealthView
          health={health}
          topic={topic}
          onTopic={(next) => navigate({ search: { topic: next }, replace: true })}
        />
      )}
    </Loaded>
  );
}

export function ProductCost() {
  const { id } = costRoute.useParams();
  const search = costRoute.useSearch();
  const navigate = costRoute.useNavigate();
  const found = useQuery({
    ...priceQueries.product(id, search),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <CostFilters search={search} onChange={(next) => navigate({ search: next, replace: true })} />
      <Loaded query={found}>
        {(answer) => (
          <PartsCostView cost={answer.cost}>
            {answer.boards.length > 0 && <PaidBoards answer={answer} />}
          </PartsCostView>
        )}
      </Loaded>
    </>
  );
}

/** What was last paid for each assembled board, for one product. */
function PaidBoards({ answer }: { answer: Answer }) {
  const { currency } = answer.cost;
  const columns: Column<LastPurchase>[] = [
    {
      key: "pcb",
      header: "PCB",
      main: true,
      cell: (board) => (
        <>
          <PcbLink pcb={board.pcb} />
          <Sub>
            <RevisionLink revision={board.revision} prefix="Revision " />
          </Sub>
        </>
      ),
    },
    { key: "quantity", header: "Per product", numeric: true, cell: (board) => board.quantity },
    {
      key: "supplier",
      header: "Last purchase",
      cell: (board) =>
        board.supplier ? (
          <>
            {board.supplier}
            {board.ordered_on && (
              <Sub>
                <Day at={board.ordered_on} />
              </Sub>
            )}
          </>
        ) : (
          <Muted>None</Muted>
        ),
    },
    {
      key: "price",
      header: "Paid for one",
      numeric: true,
      cell: (board) => board.price && board.currency && formatPrice(board.price, board.currency),
    },
    {
      key: "total",
      header: "For one product",
      numeric: true,
      cell: (board) =>
        board.total
          ? formatMoney(board.total, currency)
          : board.price && <Muted>No exchange rate</Muted>,
    },
  ];
  return (
    <Section
      title="Really paid for assembled boards"
      note={
        answer.boards_total &&
        `All boards of one product: ${formatMoney(answer.boards_total, currency)}.`
      }
    >
      <Table
        label="Really paid for assembled boards"
        columns={columns}
        rows={answer.boards}
        rowKey={(board) => board.pcb.id}
      />
    </Section>
  );
}

export function ProductHistory() {
  const { id } = historyRoute.useParams();
  const { page } = historyRoute.useSearch();
  const navigate = historyRoute.useNavigate();
  const { data: product } = useSuspenseQuery(productQueries.one(id));
  return (
    <History
      of={product.name}
      query={productQueries.history(id, page)}
      onPage={(next) => navigate({ search: { page: next } })}
    />
  );
}
