import { createMemoryHistory, createRouter } from "@tanstack/react-router";
import { expect, test } from "vitest";
import { queryClient } from "@/api";
import { routeTree } from "./routes";

const router = createRouter({
  routeTree,
  context: { queryClient },
  history: createMemoryHistory(),
});

/** The page that an address leads to, with what it takes from the address. */
function page(address: string) {
  const { fullPath, params } = router.matchRoutes(address, {}).at(-1) ?? {};
  return [fullPath, params];
}

// People store the addresses of parts, so each of them has to go on working.
test.each([
  ["/parts", "/parts", {}],
  ["/parts/", "/parts", {}],
  ["/parts/new", "/parts/new", {}],
  ["/parts/1102-001", "/parts/$kpn", { kpn: "1102-001" }],
  ["/parts/1102-001/", "/parts/$kpn", { kpn: "1102-001" }],
  ["/parts/1102-001/edit", "/parts/$kpn/edit", { kpn: "1102-001" }],
  ["/parts/C0805-1U~2F25", "/parts/$kpn", { kpn: "C0805-1U/25" }],
  ["/parts/C0805-1U%2F25", "/parts/$kpn", { kpn: "C0805-1U/25" }],
  ["/parts/C0805-1U~2F25/history", "/parts/$kpn/history", { kpn: "C0805-1U/25" }],
  ["/parts/10k%201%25", "/parts/$kpn", { kpn: "10k 1%" }],
  ["/parts/C0805-1U/25", "/parts/$", { _splat: "C0805-1U/25" }],
])("%s leads to %s", (address, route, params) => {
  expect(page(address)).toMatchObject([route, params]);
});

test("the address of a part is written in the way that lasts", () => {
  const { href } = router.buildLocation({ to: "/parts/$kpn", params: { kpn: "C0805-1U/25" } });
  expect(href).toBe("/parts/C0805-1U~2F25");
});
