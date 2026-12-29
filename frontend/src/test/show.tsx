import { QueryClientProvider } from "@tanstack/react-query";
import {
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
  useLocation,
} from "@tanstack/react-router";
import { render, screen } from "@testing-library/react";
import userEvent, { type UserEvent } from "@testing-library/user-event";
import type { ReactNode } from "react";
import { vi } from "vitest";
import { queryClient } from "@/api";

/**
 * Shows something as part of a page, with everything around it that links and forms need. Every
 * link leads to another page, which can wait for something.
 */
export async function show(content: ReactNode, next?: Promise<unknown>): Promise<UserEvent> {
  const root = createRootRoute();
  const router = createRouter({
    routeTree: root.addChildren([
      createRoute({ getParentRoute: () => root, path: "/", component: () => content }),
      createRoute({
        getParentRoute: () => root,
        path: "$",
        loader: () => next,
        component: Elsewhere,
      }),
    ]),
    history: createMemoryHistory({ initialEntries: ["/"] }),
  });
  await router.load();
  const { container } = render(
    <QueryClientProvider client={queryClient}>
      {/* The type of the real router knows only the addresses of PartStudio. */}
      <RouterProvider router={router as never} />
    </QueryClientProvider>,
  );
  await vi.waitFor(() => {
    if (!container.firstElementChild) throw new Error("Nothing is shown yet");
  });
  return userEvent.setup();
}

function Elsewhere() {
  return (
    <>
      <p>Another page</p>
      <p>{useLocation().pathname}</p>
    </>
  );
}

/** Answers the next requests in this order. */
export function answer(...answers: { status?: number; body?: unknown }[]) {
  const requests: Request[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    requests.push(input instanceof Request ? input : new Request(input, init));
    const next = answers.shift();
    if (!next) throw new Error("No answer was prepared for this request");
    const { status = 200, body } = next;
    const type = status < 400 ? "application/json" : "application/problem+json";
    return new Response(body === undefined ? null : JSON.stringify(body), {
      status,
      headers: { "Content-Type": type },
    });
  });
  return requests;
}

export const press = (user: UserEvent, name: string) =>
  user.click(screen.getByRole("button", { name }));
