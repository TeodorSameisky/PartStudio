import { queryOptions } from "@tanstack/react-query";
import { api, read } from "@/api";

export interface PcbSearch {
  q?: string | undefined;
  page?: number | undefined;
}

export const pcbQueries = {
  list: (search: PcbSearch) =>
    queryOptions({
      queryKey: ["pcbs", "list", search],
      queryFn: ({ signal }) => read(api.GET("/api/v1/pcbs", { params: { query: search }, signal })),
    }),
  one: (id: string) =>
    queryOptions({
      queryKey: ["pcbs", id],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/pcbs/{pcb_id}", { params: { path: { pcb_id: id } }, signal })),
    }),
  history: (id: string, page = 1) =>
    queryOptions({
      queryKey: ["pcbs", id, "history", page],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/pcbs/{pcb_id}/history", {
            params: { path: { pcb_id: id }, query: { page } },
            signal,
          }),
        ),
    }),
};

const path = (id: string) => ({ params: { path: { revision_id: id } } });

/** One revision of a PCB. Its parts load separately, so that a page asks only for what it shows. */
export const revisionQueries = {
  one: (id: string) =>
    queryOptions({
      queryKey: ["pcb-revisions", id],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/pcb-revisions/{revision_id}", { ...path(id), signal })),
    }),
  bom: (id: string) =>
    queryOptions({
      queryKey: ["pcb-revisions", id, "bom"],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/pcb-revisions/{revision_id}/bom", { ...path(id), signal })),
    }),
  health: (id: string) =>
    queryOptions({
      queryKey: ["pcb-revisions", id, "health"],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/pcb-revisions/{revision_id}/health", { ...path(id), signal })),
    }),
  /** What changed since another revision, by default since the last released one. */
  comparison: (id: string, base?: string) =>
    queryOptions({
      queryKey: ["pcb-revisions", id, "comparison", base],
      queryFn: ({ signal }) =>
        read(
          api.GET("/api/v1/pcb-revisions/{revision_id}/comparison", {
            params: { path: { revision_id: id }, query: { base_id: base ?? null } },
            signal,
          }),
        ),
    }),
  downloads: (id: string) =>
    queryOptions({
      queryKey: ["pcb-revisions", id, "downloads"],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/pcb-revisions/{revision_id}/bom-downloads", { ...path(id), signal })),
    }),
};
