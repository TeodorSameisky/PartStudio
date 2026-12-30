/** Every page of the app, wide and narrow, light and dark, and with nothing but the keyboard. */
import { readFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import type { APIRequestContext } from "@playwright/test";
import { accessible, button, expect, fits, heading, test } from "./test";

/** One address for every page, with things that the example library has. */
async function addresses(request: APIRequestContext): Promise<string[]> {
  const list = async <Item>(path: string): Promise<Item[]> => {
    const answer = await (await request.get(`/api/v1/${path}`)).json();
    return Array.isArray(answer) ? answer : answer.items;
  };
  const id = async (path: string): Promise<string> =>
    (await list<{ id: string }>(path))[0]?.id ?? "";
  const [product, pcb, mpn] = [await id("products"), await id("pcbs?q=Control"), await id("mpns")];
  const board = await (await request.get(`/api/v1/pcbs/${pcb}`)).json();
  const revision = board.revisions[0].id;
  const discussed = await id("mpns?q=WSL2512R0100FEA"); // with an image in a comment
  const [maker, role] = [await id("manufacturers"), await id("roles")];
  const organisation = await id("organisations");
  const person = (await list<{ person: { id: string } }>("people"))[0]?.person.id;
  const offers = await list<{ id: string }>("price-lists");
  const [symbol, footprint] = [await id("library?q=Gate_driver"), await id("library?q=SOIC-8")];
  const drawn = await (await request.get(`/api/v1/library/${footprint}`)).json();
  return [
    "/search?q=10k",
    "/reviews",
    `/reviews/pcb_revision/${revision}`,
    `/reviews/mpn/${discussed}`,
    drawn.versions[0].change.link, // of CAD data
    "/parts?category=1102",
    "/parts/new",
    "/parts/1102-013",
    "/parts/C0805-1U~2F25",
    "/parts/1102-001/edit",
    "/parts/1102-013/history",
    "/mpns",
    "/mpns/new",
    `/mpns/${mpn}`,
    `/mpns/${mpn}/edit`,
    `/mpns/${mpn}/history`,
    "/manufacturers",
    `/manufacturers/${maker}`,
    "/library",
    `/library/${symbol}`,
    `/library/${footprint}`,
    "/sustaining",
    `/offers/${offers[0]?.id}`,
    "/price-lists/new",
    "/products",
    "/products/new",
    `/products/${product}`,
    `/products/${product}/health`,
    `/products/${product}/cost`,
    `/products/${product}/history`,
    `/products/${product}/edit`,
    "/pcbs",
    "/pcbs/new",
    `/pcbs/${pcb}`,
    `/pcbs/${pcb}/history`,
    `/pcbs/${pcb}/edit`,
    `/pcb-revisions/${revision}`,
    `/pcb-revisions/${revision}/health`,
    `/pcb-revisions/${revision}/cost`,
    `/pcb-revisions/${revision}/files`,
    `/pcb-revisions/${revision}/changes`,
    `/pcb-revisions/${revision}/downloads`,
    "/account",
    "/account/kicad",
    "/account/ai-clients",
    "/admin/people",
    `/admin/people/${person}`,
    "/admin/roles",
    "/admin/roles/new",
    `/admin/roles/${role}`,
    "/admin/groups",
    "/admin/categories",
    "/admin/categories/new",
    "/admin/categories/1102",
    "/admin/organisations",
    `/admin/organisations/${organisation}`,
    "/admin/kicad",
    "/admin/ai-clients",
    "/admin/price-providers",
    "/admin/currency",
    "/admin/jobs",
    "/admin/audit-log",
  ];
}

/** The addresses in the code, so that a new page cannot be forgotten above. */
function routes(): string[] {
  const code = readFileSync("src/app/routes.tsx", "utf8");
  const made = /const (\w+) = createRoute\(\{\s*getParentRoute: \(\) => (\w+),\s*path: "([^"]+)"/g;
  const paths = new Map([["root", ""]]);
  for (const [, name = "", parent = "", path] of code.matchAll(made)) {
    paths.set(name, `${paths.get(parent)}${path}`);
  }
  // Some only lead on to another page: the start of an area, and part numbers with a slash.
  return [...paths.values()].filter((path) => path && !/\/\$?$/.test(path) && path !== "/admin");
}

// Contrast takes the longest to check, and only the colours change it.
const contrast = "color-contrast";
const parts = 4;
for (let part = 0; part < parts; part++) {
  test(`every page fits and can be used by everybody (${part + 1} of ${parts})`, async ({ as }) => {
    test.setTimeout(180_000);
    const admin = await as("admin");
    const all = await addresses(admin.request);
    for (const address of all.filter((_, index) => index % parts === part)) {
      await admin.setViewportSize({ width: 1440, height: 900 });
      await admin.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
      await admin.goto(address);
      await expect(admin.getByRole("heading", { level: 1 })).toHaveCount(1);
      await expect(admin).toHaveTitle(/.+ · PartStudio$/);
      await expect(admin.getByText("Loading…")).toHaveCount(0);
      await fits(admin, `${address}, wide`);
      await accessible(new AxeBuilder({ page: admin }), `${address}, light`);
      await admin.emulateMedia({ colorScheme: "dark" });
      await accessible(new AxeBuilder({ page: admin }).withRules(contrast), `${address}, dark`);
      await admin.setViewportSize({ width: 1000, height: 800 });
      await fits(admin, `${address}, medium`);
      await admin.setViewportSize({ width: 360, height: 740 });
      await fits(admin, `${address}, narrow`);
      await accessible(
        new AxeBuilder({ page: admin }).disableRules(contrast),
        `${address}, narrow`,
      );
    }
  });
}

test("the check above knows every page", async ({ as }) => {
  const admin = await as("admin");
  const all = (await addresses(admin.request)).map((address) => address.split("?")[0] ?? "");
  const missing = routes().filter((path) => {
    const pattern = new RegExp(`^${path.replaceAll(/\$\w+/g, "[^/]+")}$`);
    return !all.some((address) => pattern.test(address));
  });
  expect(missing).toEqual([]);
});

test("everything works without a mouse", async ({ as }) => {
  const ada = await as("ada");
  await ada.goto("/parts/1102-011");
  await expect(heading(ada, "1102-011")).toBeVisible();
  await ada.keyboard.press("Tab");
  await expect(ada.getByRole("link", { name: "Skip to content" })).toBeFocused();
  await ada.keyboard.press("Enter");
  await ada.keyboard.press("Tab");
  await expect(ada.getByRole("main").getByRole("link").first()).toBeFocused();

  // A window takes the focus, keeps it, and gives it back.
  const add = button(ada, "Add an MPN");
  await add.focus();
  await ada.keyboard.press("Enter");
  const dialog = ada.getByRole("dialog");
  const mpn = dialog.getByLabel("MPN", { exact: true });
  await expect(mpn).toBeFocused();
  await ada.keyboard.type("CRCW");
  await expect(ada.getByRole("option", { disabled: false }).first()).toBeVisible();
  await ada.keyboard.press("ArrowDown");
  await ada.keyboard.press("Enter");
  await expect(mpn).toHaveValue(/^CRCW\w+/);
  for (let step = 0; step < 6; step++) await ada.keyboard.press("Tab");
  expect(await dialog.evaluate((node) => node.contains(document.activeElement))).toBe(true);
  await ada.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(add).toBeFocused();

  // A new page starts at its title.
  await ada.getByRole("link", { name: "Products" }).focus();
  await ada.keyboard.press("Enter");
  await expect(heading(ada, "Products")).toBeFocused();
});

test("GitHub's form for an issue opens with the version that runs", async ({ as }) => {
  const dana = await as("dana");
  // No test reaches the internet.
  await dana.context().route("https://github.com/**", (route) => route.fulfill({ body: "GitHub" }));
  await dana.goto("/reviews");
  const opening = dana.waitForEvent("popup");
  await dana.getByRole("link", { name: "Report an issue" }).click();
  await expect(await opening).toHaveURL(
    /\/issues\/new\/choose\?version=0123456789abcdef0123456789abcdef01234567&browser=/,
  );
});

test("on a phone the menu opens from the side", async ({ as }) => {
  const dana = await as("dana");
  await dana.setViewportSize({ width: 390, height: 780 });
  await dana.goto("/parts");
  await expect(dana.getByRole("link", { name: "Products" })).toHaveCount(0);
  await button(dana, "Menu").click();
  await dana.getByRole("link", { name: "Products" }).click();
  await expect(heading(dana, "Products")).toBeVisible();
  await expect(dana.getByRole("dialog")).toHaveCount(0);
});
