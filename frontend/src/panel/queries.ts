import { queryOptions } from "@tanstack/react-query";
import { api, read } from "@/api";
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
};
