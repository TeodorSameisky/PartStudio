import { queryOptions } from "@tanstack/react-query";
import { api, type PartStatus, read } from "@/api";

/** The filters of the part list, as they stand in the address. */
export interface PartSearch {
  q?: string | undefined;
  /** The ID of an organisation. */
  organisation?: string | undefined;
  category?: string | undefined;
  status?: PartStatus | undefined;
  /** Conditions for parameters: "<ID>:<value, range or limit>". */
  value?: string[] | undefined;
  sort?: string | undefined;
  page?: number | undefined;
}

/** What "Where used" lists besides what is current. */
export interface UsageSearch {
  replaced?: boolean | undefined;
  discontinued?: boolean | undefined;
}

export const partQueries = {
  list: (search: PartSearch) =>
    queryOptions({
      queryKey: ["parts", "list", search],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/parts", { params: { query: search }, signal })),
    }),
  one: (kpn: string) =>
    queryOptions({
      queryKey: ["parts", kpn],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/parts/{kpn}", { params: { path: { kpn } }, signal })),
    }),
  draft: (kpn: string) =>
    queryOptions({
      queryKey: ["parts", kpn, "draft"],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/parts/{kpn}/draft", { params: { path: { kpn } }, signal })),
    }),
  mpns: (kpn: string) =>
    queryOptions({
      queryKey: ["parts", kpn, "mpns"],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/parts/{kpn}/mpns", { params: { path: { kpn } }, signal })),
    }),
  mpnSuggestions: (kpn: string, q: string) =>
    queryOptions({
      queryKey: ["parts", kpn, "mpn-suggestions", q],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/parts/{kpn}/mpn-suggestions", {
            params: { path: { kpn }, query: { q } },
            signal,
          }),
        ),
    }),
  usage: (kpn: string, { replaced = false, discontinued = false }: UsageSearch) =>
    queryOptions({
      queryKey: ["parts", kpn, "usage", { replaced, discontinued }],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/parts/{kpn}/usage", {
            params: { path: { kpn }, query: { replaced, discontinued } },
            signal,
          }),
        ),
    }),
  revisions: (kpn: string) =>
    queryOptions({
      queryKey: ["parts", kpn, "revisions"],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/parts/{kpn}/revisions", { params: { path: { kpn } }, signal })),
    }),
  history: (kpn: string, page = 1) =>
    queryOptions({
      queryKey: ["parts", kpn, "history", page],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/parts/{kpn}/history", {
            params: { path: { kpn }, query: { page } },
            signal,
          }),
        ),
    }),
  revision: (id: string) =>
    queryOptions({
      queryKey: ["part-revisions", id],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/part-revisions/{revision_id}", {
            params: { path: { revision_id: id } },
            signal,
          }),
        ),
    }),
  use: (id: string) =>
    queryOptions({
      queryKey: ["mpn-uses", id],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/mpn-uses/{use_id}", { params: { path: { use_id: id } }, signal })),
    }),
};

export const categoryQueries = {
  all: () =>
    queryOptions({
      queryKey: ["categories"],
      queryFn: ({ signal }) => read(api.GET("/api/v1/categories", { signal })),
    }),
  one: (code: string) =>
    queryOptions({
      queryKey: ["categories", code],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/categories/{code}", { params: { path: { code } }, signal })),
    }),
};

export const organisationQueries = {
  all: () =>
    queryOptions({
      queryKey: ["organisations"],
      queryFn: ({ signal }) => read(api.GET("/api/v1/organisations", { signal })),
    }),
  one: (id: string) =>
    queryOptions({
      queryKey: ["organisations", id],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/organisations/{organisation_id}", {
            params: { path: { organisation_id: id } },
            signal,
          }),
        ),
    }),
  /** Which number a new part would get, and which are reserved for existing parts. */
  numbers: (id: string, category: string) =>
    queryOptions({
      queryKey: ["organisations", id, "numbers", category],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/organisations/{organisation_id}/numbers", {
            params: { path: { organisation_id: id }, query: { category } },
            signal,
          }),
        ),
    }),
};
