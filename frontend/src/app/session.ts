import { queryOptions, useSuspenseQuery } from "@tanstack/react-query";
import { api, type Privilege, read, type Session } from "@/api";

/** Who is signed in. Privileges can change at any time, so it is asked for again regularly. */
export const sessionQuery = queryOptions({
  queryKey: ["session"],
  queryFn: ({ signal }) => read(api.GET("/api/v1/session", { signal })),
  staleTime: 60_000,
});

/** Whoever is signed out comes back to the same page afterwards. */
export function goToSignIn(): void {
  const here = window.location.pathname + window.location.search;
  window.location.assign(`/accounts/login/?next=${encodeURIComponent(here)}`);
}

export function may(session: Session, ...privileges: Privilege[]): boolean {
  return privileges.every((privilege) => session.privileges.includes(privilege));
}

export function useSession(): Session {
  return useSuspenseQuery(sessionQuery).data;
}

/**
 * Whether to show something at all. The server checks every request itself: this only keeps
 * buttons away that would not work.
 */
export function useMay(): (...privileges: Privilege[]) => boolean {
  const session = useSession();
  return (...privileges) => may(session, ...privileges);
}
