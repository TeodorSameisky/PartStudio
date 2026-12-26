/** Small lists that several areas need. */
import { queryOptions } from "@tanstack/react-query";
import { api, read } from "@/api";

export const suppliersQuery = queryOptions({
  queryKey: ["suppliers"],
  queryFn: ({ signal }) => read(api.GET("/api/v1/suppliers", { signal })),
});

export function manufacturerNames(q: string) {
  return queryOptions({
    queryKey: ["manufacturers", "suggestions", q],
    queryFn: ({ signal }) =>
      read(api.GET("/api/v1/manufacturer-suggestions", { params: { query: { q } }, signal })),
  });
}

/** All privileges with their names. They only change with a new version of PartStudio. */
export const privilegesQuery = queryOptions({
  queryKey: ["privileges"],
  queryFn: ({ signal }) => read(api.GET("/api/v1/privileges", { signal })),
  staleTime: Number.POSITIVE_INFINITY,
  meta: { kept: true },
});

/** The security keys of the person who is signed in. Only the emergency administrator has any. */
export const securityKeysQuery = queryOptions({
  queryKey: ["security-keys"],
  queryFn: ({ signal }) => read(api.GET("/api/v1/session/security-keys", { signal })),
});

/** What KiCad gets, and the computers of the person who is signed in. */
export const kicadQuery = queryOptions({
  queryKey: ["kicad"],
  queryFn: ({ signal }) => read(api.GET("/api/v1/kicad", { signal })),
});

/** The AI clients of the person who is signed in. */
export const connectionsQuery = queryOptions({
  queryKey: ["connections"],
  queryFn: ({ signal }) => read(api.GET("/api/v1/connections", { signal })),
});
