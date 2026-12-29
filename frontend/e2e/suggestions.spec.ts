/** Fields that know what somebody may look for show it on a click, before anybody types. */
import { button, expect, test } from "./test";

interface Place {
  field: string;
  /** One of the things it offers. */
  offers: string | RegExp;
  page: string;
  /** Links that lead on from this page. None of them is on a page before its own. */
  links?: string[];
  /** The button of the window with the field. */
  opens?: string;
}

const part = "/parts/1102-001";
const places: Place[] = [
  { field: "Symbol", offers: /^Gate_driver_2ch/, page: part, opens: "Edit" },
  { field: "Footprint", offers: /^SOIC-8/, page: part, opens: "Edit" },
  { field: "MPN", offers: /Yageo/, page: part, opens: "Add an MPN" },
  { field: "Replaced by", offers: /^1102-002/, page: part, opens: "Do not use any more" },
  { field: "Supplier", offers: "Example EMS", page: part, opens: "Enter an offer" },
  { field: "Supplier", offers: "Example EMS", page: "/price-lists/new" },
  {
    field: "Supplier",
    offers: "Example EMS",
    page: "/pcbs?q=Gate+driver",
    links: ["B", "Cost"],
    opens: "Enter a purchase",
  },
  {
    field: "Part number",
    offers: /^1102-002/,
    page: "/products",
    links: ["CS 100"],
    opens: "Add a part",
  },
  { field: "Manufacturer", offers: "Yageo", page: "/mpns/new" },
  {
    field: "Manufacturer that stays",
    offers: "Yageo",
    page: "/manufacturers",
    links: ["Vishay"],
    opens: "Merge with another manufacturer",
  },
];

for (const { field, offers, page, links = [], opens } of places) {
  test(`${field} offers something: ${opens ?? page}`, async ({ as }) => {
    const admin = await as("admin");
    await admin.goto(page);
    for (const name of links) await admin.getByRole("link", { name, exact: true }).click();
    if (opens) await button(admin, opens).click();
    const place = opens ? admin.getByRole("dialog") : admin.getByRole("main");
    const input = place.getByRole("combobox", { name: field });
    const list = admin.getByRole("listbox");
    const wanted = list.getByRole("option", { name: offers }).first();
    await expect(input).toBeVisible();
    await expect(list).toHaveCount(0);

    await input.click();
    await expect(wanted).toBeVisible();
    await admin.keyboard.press("Escape"); // closes only the list
    await expect(list).toHaveCount(0);
    await expect(input).toBeVisible();

    await admin.keyboard.press("ArrowDown");
    await wanted.click();
    await expect(input).not.toHaveValue("");
    await expect(list).toHaveCount(0);
    await input.click(); // the choice does not hide the others
    await expect(wanted).toBeVisible();
  });
}

test("nobody gets what was found for an earlier text", async ({ as }) => {
  const admin = await as("admin");
  const answer = Promise.withResolvers<void>();
  await admin.route(/mpn-suggestions\?q=./, async (route) => {
    await answer.promise;
    await route.continue();
  });
  await admin.goto(part);
  await button(admin, "Add an MPN").click();
  const mpn = admin.getByRole("dialog").getByRole("combobox", { name: "MPN" });
  await mpn.click();
  await expect(admin.getByRole("option").first()).toBeVisible();

  await admin.keyboard.type("CRCW");
  await admin.keyboard.press("ArrowDown");
  await admin.keyboard.press("Enter");
  await expect(mpn).toHaveValue("CRCW");

  answer.resolve();
  await expect(admin.getByRole("option", { disabled: false }).first()).toBeVisible();
  await admin.keyboard.press("ArrowDown");
  await admin.keyboard.press("Enter");
  await expect(mpn).toHaveValue(/^CRCW\w+/);
});

test("a list is never in the way of the next step", async ({ as }) => {
  const ada = await as("ada");
  await ada.goto("/price-lists/new");
  const supplier = ada.getByLabel("Supplier");
  const next = ada.getByLabel("Offer number");

  // Nobody has to close it first: one click beside it is enough.
  await supplier.click();
  await expect(ada.getByRole("option", { name: "Example EMS" })).toBeVisible();
  await next.click();
  await expect(ada.getByRole("listbox")).toHaveCount(0);
  await expect(next).toBeFocused();

  // A new name has no suggestion, so there is no list, and everything else stays in reach.
  await supplier.fill("Nobody has bought here");
  await expect(supplier).toHaveAttribute("aria-expanded", "false");
  await expect(button(ada, "Import")).toBeVisible();
});
