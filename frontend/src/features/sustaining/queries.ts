import { queryOptions } from "@tanstack/react-query";
import { api, read } from "@/api";

/** Every list on the page has its own pages. */
export interface SustainingSearch {
  risk?: number | undefined;
  missing?: number | undefined;
  lists?: number | undefined;
}

export const sustainingQueries = {
  checksDue: () =>
    queryOptions({
      queryKey: ["sustaining", "checks-due"],
      queryFn: ({ signal }) => read(api.GET("/api/v1/sustaining/checks-due", { signal })),
    }),
  atRisk: (page = 1) =>
    queryOptions({
      queryKey: ["sustaining", "parts-at-risk", page],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/sustaining/parts-at-risk", {
            params: { query: { page, page_size: 50 } },
            signal,
          }),
        ),
    }),
  withoutMpn: (page = 1) =>
    queryOptions({
      queryKey: ["sustaining", "parts-without-mpn", page],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/sustaining/parts-without-mpn", {
            params: { query: { page, page_size: 50 } },
            signal,
          }),
        ),
    }),
};
