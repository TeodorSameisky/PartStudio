import { queryOptions } from "@tanstack/react-query";
import { api, read, type TrialRow } from "@/api";
import { categoryQueries } from "@/features/parts/queries";

export interface PanelSearch {
  q?: string | undefined;
  /** Its code. */
  category?: string | undefined;
  page?: number | undefined;
}

// Nothing in the panel changes a part, so nothing has to be asked again after it was placed.
const kept = { meta: { kept: true } };

export const panelQueries = {
  parts: (search: PanelSearch) =>
    queryOptions({
      queryKey: ["components", "list", search],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/kicad/components", { params: { query: search }, signal })),
      ...kept,
    }),
  part: (kpn: string) =>
    queryOptions({
      queryKey: ["components", kpn],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/kicad/components/{kpn}", { params: { path: { kpn } }, signal })),
      ...kept,
    }),
  categories: () => ({ ...categoryQueries.all(), ...kept }),
  /** What can be tried before somebody decides. */
  trials: () =>
    queryOptions({
      queryKey: ["trials"],
      queryFn: ({ signal }) => read(api.GET("/api/v1/kicad/reviews", { signal })),
      refetchInterval: 60_000,
      ...kept,
    }),
  trial: (trial: TrialRow) =>
    queryOptions({
      queryKey: ["trials", trial.kind, trial.id, trial.kpn],
      queryFn: ({ signal }) =>
        read(api.GET("/api/v1/kicad/reviews/{kind}/{subject_id}/{kpn}", { ...at(trial), signal })),
      ...kept,
    }),
};

/** What KiCad needs to place it. */
export const files = {
  part: (kpn: string) =>
    read(api.GET("/api/v1/kicad/components/{kpn}/files", { params: { path: { kpn } } })),
  trial: (trial: TrialRow) =>
    read(api.GET("/api/v1/kicad/reviews/{kind}/{subject_id}/{kpn}/files", at(trial))),
};

const at = ({ kind, id, kpn }: TrialRow) => ({ params: { path: { kind, subject_id: id, kpn } } });
