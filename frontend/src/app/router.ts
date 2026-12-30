import { createRouter } from "@tanstack/react-router";
import { queryClient } from "@/api";
import { parseSearch, stringifySearch } from "./address";
import { ErrorPage, NotFoundPage, PendingPage } from "./ErrorPage";
import { routeTree } from "./routes";

export const router = createRouter({
  routeTree,
  context: { queryClient },
  parseSearch,
  stringifySearch,
  scrollRestoration: true,
  // Another part is another page. Otherwise an open dialog would stay and add its MPN to that part.
  defaultRemountDeps: ({ params }) => params,
  // Pages start to load when the pointer rests on a link. The query cache decides what is fresh.
  defaultPreload: "intent",
  defaultPreloadDelay: 100,
  defaultPreloadStaleTime: 0,
  defaultPendingMs: 400,
  defaultErrorComponent: ErrorPage,
  defaultNotFoundComponent: NotFoundPage,
  defaultPendingComponent: PendingPage,
});

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}

// A new page starts at its title, also for the keyboard and for screen readers.
router.subscribe("onRendered", ({ pathChanged, fromLocation }) => {
  if (!pathChanged || !fromLocation) return;
  const content = document.getElementById("content");
  if (content && !content.contains(document.activeElement)) {
    content.querySelector("h1")?.focus({ preventScroll: true });
  }
});
