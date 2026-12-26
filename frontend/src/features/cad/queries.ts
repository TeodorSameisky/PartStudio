import { queryOptions } from "@tanstack/react-query";
import { api, type CadContent, type ItemKind, type ItemVersionInfo, read } from "@/api";

/** The filters of the library, as they stand in the address. */
export interface LibrarySearch {
  q?: string | undefined;
  kind?: ItemKind | undefined;
  unused?: boolean | undefined;
  page?: number | undefined;
}

/** Asks again as long as the worker makes a 3D view that the page shows. */
function until(items: readonly (ItemVersionInfo | null | undefined)[]): number | false {
  return items.some((item) => item?.footprint?.model?.state === "waiting") && 3_000;
}

const footprints = (...contents: (CadContent | null | undefined)[]) =>
  contents.map((content) => content?.footprint);

export const cadQueries = {
  /** The symbol, the footprint and the 3D model of a part. */
  part: (kpn: string) =>
    queryOptions({
      queryKey: ["parts", kpn, "cad"],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/parts/{kpn}/cad", { params: { path: { kpn } }, signal })),
      refetchInterval: ({ state: { data } }) => until(footprints(data?.approved, data?.open)),
    }),
  /** What a review decides about. */
  change: (id: string) =>
    queryOptions({
      queryKey: ["cad-changes", id],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/cad-changes/{change_id}", {
            params: { path: { change_id: id } },
            signal,
          }),
        ),
      refetchInterval: ({ state: { data } }) =>
        until([
          ...footprints(data?.content, data?.before),
          ...(data?.items.flatMap((item) => [item.now, item.before]) ?? []),
        ]),
    }),
  /** Where the pins or pads are in a drawing. It never changes for the same drawing. */
  spots: ({ id, drawing }: ItemVersionInfo) =>
    queryOptions({
      queryKey: ["cad-versions", id, "spots", drawing],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/cad-versions/{version_id}/spots", {
            params: { path: { version_id: id }, query: { v: drawing } },
            signal,
          }),
        ),
      staleTime: Number.POSITIVE_INFINITY,
    }),
  /** What the KiCad Library Convention says. That changes with the drawing only. */
  klc: ({ id, drawing }: ItemVersionInfo) =>
    queryOptions({
      queryKey: ["cad-versions", id, "klc", drawing],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/cad-versions/{version_id}/klc", {
            params: { path: { version_id: id } },
            signal,
          }),
        ),
      staleTime: Number.POSITIVE_INFINITY,
      meta: { kept: true },
    }),
  library: (search: LibrarySearch) =>
    queryOptions({
      queryKey: ["library", "list", search],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/library", { params: { query: search }, signal })),
    }),
  item: (id: string) =>
    queryOptions({
      queryKey: ["library", id],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/library/{item_id}", { params: { path: { item_id: id } }, signal })),
      refetchInterval: ({ state: { data } }) => until([data?.shown]),
    }),
  itemParts: (id: string, page = 1) =>
    queryOptions({
      queryKey: ["library", id, "parts", page],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/library/{item_id}/parts", {
            params: { path: { item_id: id }, query: { page } },
            signal,
          }),
        ),
    }),
};
