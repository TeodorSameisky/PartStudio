import { queryOptions } from "@tanstack/react-query";
import { api, type MpnStatus, type Rohs, read } from "@/api";

export type MpnState = "open" | "draft" | "in_review" | "approved" | "discarded";

export interface MpnSearch {
  q?: string | undefined;
  state?: MpnState | undefined;
  status?: MpnStatus | undefined;
  rohs?: Rohs | undefined;
  custom_made?: boolean | undefined;
  due?: boolean | undefined;
  page?: number | undefined;
}

export const mpnQueries = {
  list: (search: MpnSearch) =>
    queryOptions({
      queryKey: ["mpns", "list", search],
      queryFn: ({ signal }) => read(api.GET("/api/v1/mpns", { params: { query: search }, signal })),
    }),
  one: (id: string) =>
    queryOptions({
      queryKey: ["mpns", id],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/mpns/{mpn_id}", { params: { path: { mpn_id: id } }, signal })),
    }),
  history: (id: string, page = 1) =>
    queryOptions({
      queryKey: ["mpns", id, "history", page],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/mpns/{mpn_id}/history", {
            params: { path: { mpn_id: id }, query: { page } },
            signal,
          }),
        ),
    }),
};

export interface ManufacturerSearch {
  q?: string | undefined;
  page?: number | undefined;
}

export const manufacturerQueries = {
  list: (search: ManufacturerSearch) =>
    queryOptions({
      queryKey: ["manufacturers", "list", search],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/manufacturers", { params: { query: search }, signal })),
    }),
  one: (id: string) =>
    queryOptions({
      queryKey: ["manufacturers", id],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/manufacturers/{manufacturer_id}", {
            params: { path: { manufacturer_id: id } },
            signal,
          }),
        ),
    }),
};
