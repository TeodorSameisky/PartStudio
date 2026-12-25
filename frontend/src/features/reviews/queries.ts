import { queryOptions } from "@tanstack/react-query";
import { api, read } from "@/api";

export const reviewQueries = {
  inbox: () =>
    queryOptions({
      queryKey: ["reviews"],
      queryFn: ({ signal }) => read(api.GET("/api/v1/reviews", { signal })),
    }),
  count: () =>
    queryOptions({
      queryKey: ["reviews", "count"],
      queryFn: ({ signal }) => read(api.GET("/api/v1/reviews/count", { signal })),
      refetchInterval: 60_000,
    }),
  /** The approval of one item: its state, the possible steps and the conversation. */
  panel: (kind: string, id: string) =>
    queryOptions({
      queryKey: ["reviews", kind, id],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/reviews/{kind}/{subject_id}", {
            params: { path: { kind, subject_id: id } },
            signal,
          }),
        ),
    }),
  /** Who can be asked to look at a new item of this kind, or at one that exists. */
  candidates: (kind: string, id?: string) =>
    queryOptions({
      queryKey: ["reviews", kind, id ?? "new", "candidates"],
      queryFn: ({ signal }) =>
        id
          ? read(
              api.GET("/api/v1/reviews/{kind}/{subject_id}/candidates", {
                params: { path: { kind, subject_id: id } },
                signal,
              }),
            )
          : read(
              api.GET("/api/v1/review-candidates/{kind}", { params: { path: { kind } }, signal }),
            ),
      staleTime: 60_000,
    }),
};
