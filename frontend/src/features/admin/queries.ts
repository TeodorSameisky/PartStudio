import { queryOptions } from "@tanstack/react-query";
import { api, read } from "@/api";

export interface PeopleSearch {
  q?: string | undefined;
  page?: number | undefined;
}

/** The filters of the audit log, as they stand in the address. */
export interface AuditSearch {
  q?: string | undefined;
  person?: string | undefined;
  /** Only what PartStudio did by itself. */
  system?: true | undefined;
  /** Only what people did through an AI client. */
  ai?: true | undefined;
  area?: string | undefined;
  first?: string | undefined;
  last?: string | undefined;
  page?: number | undefined;
}

export const adminQueries = {
  people: (search: PeopleSearch) =>
    queryOptions({
      queryKey: ["people", "list", search],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/people", { params: { query: search }, signal })),
    }),
  person: (id: string) =>
    queryOptions({
      queryKey: ["people", id],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/people/{person_id}", { params: { path: { person_id: id } }, signal }),
        ),
    }),
  roles: () =>
    queryOptions({
      queryKey: ["roles"],
      queryFn: ({ signal }) => read(api.GET("/api/v1/roles", { signal })),
    }),
  role: (id: string) =>
    queryOptions({
      queryKey: ["roles", id],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/roles/{role_id}", { params: { path: { role_id: id } }, signal })),
    }),
  groups: () =>
    queryOptions({
      queryKey: ["group-roles"],
      queryFn: ({ signal }) => read(api.GET("/api/v1/group-roles", { signal })),
    }),
  clients: () =>
    queryOptions({
      queryKey: ["ai-clients"],
      queryFn: ({ signal }) => read(api.GET("/api/v1/ai-clients", { signal })),
    }),
  kicad: () =>
    queryOptions({
      queryKey: ["kicad", "administration"],
      queryFn: ({ signal }) => read(api.GET("/api/v1/kicad/administration", { signal })),
    }),
  providers: () =>
    queryOptions({
      queryKey: ["price-providers"],
      queryFn: ({ signal }) => read(api.GET("/api/v1/price-providers", { signal })),
    }),
  rates: () =>
    queryOptions({
      queryKey: ["exchange-rates"],
      queryFn: ({ signal }) => read(api.GET("/api/v1/exchange-rates", { signal })),
    }),
  jobs: () =>
    queryOptions({
      queryKey: ["jobs"],
      queryFn: ({ signal }) => read(api.GET("/api/v1/jobs", { signal })),
    }),
  events: ({ first, last, ...search }: AuditSearch) =>
    queryOptions({
      queryKey: ["audit-events", search, first, last],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/audit-events", {
            params: { query: { ...search, first: first ?? null, last: last ?? null } },
            signal,
          }),
        ),
    }),
  eventFilters: () =>
    queryOptions({
      queryKey: ["audit-filters"],
      queryFn: ({ signal }) => read(api.GET("/api/v1/audit-filters", { signal })),
    }),
};
