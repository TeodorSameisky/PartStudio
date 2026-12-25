import { queryOptions } from "@tanstack/react-query";
import { api, type PriceSource, read } from "@/api";

/** For how many units, and with which prices, a cost is calculated. */
export interface CostSearch {
  units?: number | undefined;
  source?: PriceSource[] | undefined;
}

export const priceQueries = {
  offers: (of: "part" | "mpn", id: string) =>
    queryOptions({
      queryKey: ["offers", of, id],
      queryFn: ({ signal }) =>
        of === "part"
          ? read(api.GET("/api/v1/parts/{kpn}/offers", { params: { path: { kpn: id } }, signal }))
          : read(
              api.GET("/api/v1/mpns/{mpn_id}/offers", {
                params: { path: { mpn_id: id } },
                signal,
              }),
            ),
    }),
  offer: (id: string) =>
    queryOptions({
      queryKey: ["offers", id],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/offers/{offer_id}", { params: { path: { offer_id: id } }, signal })),
    }),
  offerPrices: (id: string, page = 1) =>
    queryOptions({
      queryKey: ["offers", id, "prices", page],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/offers/{offer_id}/prices", {
            params: { path: { offer_id: id }, query: { page } },
            signal,
          }),
        ),
    }),
  lists: (page = 1) =>
    queryOptions({
      queryKey: ["price-lists", page],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/price-lists", { params: { query: { page, page_size: 20 } }, signal }),
        ),
    }),
  /** What the distributors said last. This never asks them. */
  distributors: (id: string) =>
    queryOptions({
      queryKey: ["distributor-prices", id],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/mpns/{mpn_id}/distributor-prices", {
            params: { path: { mpn_id: id } },
            signal,
          }),
        ),
      staleTime: 60_000,
      meta: { kept: true },
    }),
  board: (id: string, { units, source }: CostSearch) =>
    queryOptions({
      queryKey: ["cost", "pcb-revisions", id, units, source],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/pcb-revisions/{revision_id}/cost", {
            params: { path: { revision_id: id }, query: { units, source } },
            signal,
          }),
        ),
    }),
  product: (id: string, { units, source }: CostSearch) =>
    queryOptions({
      queryKey: ["cost", "products", id, units, source],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/products/{product_id}/cost", {
            params: { path: { product_id: id }, query: { units, source } },
            signal,
          }),
        ),
    }),
};
