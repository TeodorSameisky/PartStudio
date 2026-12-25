import { MutationCache, QueryClient } from "@tanstack/react-query";
import { ApiError } from "./client";

/**
 * What the server said last. After every change all visible data is asked for again: one approval
 * can alter a part, its MPNs, the inbox and the health of a board at once, and nobody should have
 * to remember which. Queries with `meta: { kept: true }` are left out.
 */
export const queryClient: QueryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5_000,
      networkMode: "always",
      retry: (failures, error) => failures < 2 && error instanceof ApiError && error.status === 0,
    },
    mutations: { networkMode: "always" },
  },
  mutationCache: new MutationCache({
    onSuccess: () => queryClient.invalidateQueries({ predicate: (query) => !query.meta?.kept }),
  }),
});
