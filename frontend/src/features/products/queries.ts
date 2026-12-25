import { queryOptions } from "@tanstack/react-query";
import { api, type Lifecycle, read } from "@/api";
import { lifecycles } from "@/labels";

/** The lifecycles as filters. Most people look for everything that is still made. */
export type LifecycleFilter = "current" | Lifecycle;

export const lifecycleFilters: Record<LifecycleFilter, string> = {
  current: "Not discontinued",
  ...lifecycles,
};

export interface ProductSearch {
  q?: string | undefined;
  lifecycle?: LifecycleFilter | undefined;
  tag?: string[] | undefined;
  page?: number | undefined;
}

const path = (id: string) => ({ params: { path: { product_id: id } } });

export const productQueries = {
  list: (search: ProductSearch) =>
    queryOptions({
      queryKey: ["products", "list", search],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/products", { params: { query: search }, signal })),
    }),
  tags: () =>
    queryOptions({
      queryKey: ["tags"],
      queryFn: ({ signal }) => read(api.GET("/api/v1/tags", { signal })),
    }),
  one: (id: string) =>
    queryOptions({
      queryKey: ["products", id],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/products/{product_id}", { ...path(id), signal })),
    }),
  /** PCBs that the product does not have yet. */
  freePcbs: (id: string) =>
    queryOptions({
      queryKey: ["products", id, "free-pcbs"],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/products/{product_id}/free-pcbs", { ...path(id), signal })),
    }),
  partSuggestions: (id: string, q: string) =>
    queryOptions({
      queryKey: ["products", id, "part-suggestions", q],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/products/{product_id}/part-suggestions", {
            params: { path: { product_id: id }, query: { q } },
            signal,
          }),
        ),
    }),
  health: (id: string) =>
    queryOptions({
      queryKey: ["products", id, "health"],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/products/{product_id}/health", { ...path(id), signal })),
    }),
  history: (id: string, page = 1) =>
    queryOptions({
      queryKey: ["products", id, "history", page],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/products/{product_id}/history", {
            params: { path: { product_id: id }, query: { page } },
            signal,
          }),
        ),
    }),
};
