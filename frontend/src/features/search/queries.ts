import { queryOptions } from "@tanstack/react-query";
import { api, read, type SearchArea } from "@/api";

export const areaNames: Record<SearchArea["area"], string> = {
  parts: "Parts",
  mpns: "MPNs",
  library: "Symbols and footprints",
  products: "Products",
  pcbs: "PCBs",
};

export function searchQuery(q: string, most: number) {
  return queryOptions({
    queryKey: ["search", q, most],
    queryFn: ({ signal }) =>
      read(api.GET("/api/v1/search", { params: { query: { q, most } }, signal })),
  });
}
