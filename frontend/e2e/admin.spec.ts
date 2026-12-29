import { button, expect, heading, row, test, unique } from "./test";

test("a new role opens a new area for a person", async ({ as }) => {
  const [admin, chris] = [await as("admin"), await as("chris")];
  const role = unique("Auditor");
  await chris.goto("/parts");
  await expect(chris.getByRole("link", { name: "Parts" }).first()).toBeVisible();
  await expect(chris.getByRole("link", { name: "Administration" })).toHaveCount(0);

  await admin.goto("/admin/roles");
  await admin.getByRole("link", { name: "New role" }).click();
  await admin.getByLabel("Name").fill(role);
  await admin.getByLabel("View the audit log").check();
  await button(admin, "Save").click();
  await expect(row(admin, role)).toContainText("Nobody");

  const assign = async (on: boolean) => {
    await admin.goto("/admin/people?q=chris");
    await row(admin, "Chris").getByRole("link").first().click();
    await admin.getByLabel(role).setChecked(on);
    await button(admin, "Save").click();
    await expect(heading(admin, "Administration")).toBeVisible();
  };
  await assign(true);
  await chris.reload();
  await chris.getByRole("link", { name: "Administration" }).click();
  await expect(chris.getByRole("heading", { name: "Audit log" })).toBeVisible();
  await expect(chris.getByRole("link", { name: "People" })).toHaveCount(0);
  await expect(chris.getByRole("listitem").filter({ hasText: role }).first()).toBeVisible();

  await assign(false);
  await admin.goto("/admin/roles");
  await admin.getByRole("link", { name: role }).click();
  await button(admin, "Delete").click();
  await admin.getByRole("dialog").getByRole("button", { name: "Delete" }).click();
  await expect(heading(admin, "Administration")).toBeVisible();
  await expect(row(admin, role)).toHaveCount(0);
});

test("groups of the sign-in provider give roles", async ({ as }) => {
  const admin = await as("admin");
  const group = unique("engineering");
  await admin.goto("/admin/groups");
  await button(admin, "Add a group").click();
  await admin.getByRole("dialog").getByLabel("Sign-in group").fill(group);
  await admin.getByRole("dialog").getByLabel("Role").selectOption("Engineer");
  await button(admin, "Add").click();
  await expect(row(admin, group)).toContainText("Engineer");
  await button(admin, `Remove ${group} for Engineer`).click();
  await button(admin, "Remove").click();
  await expect(row(admin, group)).toHaveCount(0);
});

test("the worker does a job right away", async ({ as }) => {
  const admin = await as("admin");
  await admin.goto("/admin/jobs");
  await expect(admin.getByRole("table", { name: "Jobs" })).toBeVisible();
  await expect(admin.getByText("No worker is running.")).toHaveCount(0);
  const run = admin.getByRole("button", { name: /^Run “.*(file|picture).*” now$/i });
  const job = admin.getByRole("row").filter({ has: run });
  await expect(job).toContainText("Never");
  await run.click();
  await expect(admin.getByText(/starts in a few seconds/)).toBeVisible();
  await expect(async () => {
    await admin.reload();
    await expect(job).not.toContainText("Never", { timeout: 1000 });
  }).toPass({ timeout: 20_000 });
});

test("the audit log answers who changed what", async ({ as }) => {
  const admin = await as("admin");
  await admin.goto("/admin/audit-log");
  await admin.getByLabel("Item, action, value or reason").fill("1102-900");
  await expect(admin).toHaveURL(/q=1102-900/);
  const change = admin.getByRole("main").getByRole("listitem");
  await expect(change.filter({ hasText: "Marked as do not use" })).toBeVisible();
  await admin.getByLabel("Person").selectOption({ label: "Ben Okafor" });
  await expect(admin).toHaveURL(/person=/);
  await expect(change.filter({ hasText: "Marked as do not use" })).toBeVisible();
  await admin.getByLabel("Person").selectOption({ label: "Chris Moreau" });
  await expect(admin.getByText("Nothing matches.")).toBeVisible();
});

test("providers say what is missing before they can be used", async ({ as }) => {
  const admin = await as("admin");
  await admin.goto("/admin/price-providers");
  await admin
    .getByRole("button", { name: /^Edit / })
    .first()
    .click();
  const dialog = admin.getByRole("dialog");
  await expect(dialog.getByText(/The access key is missing/)).toBeVisible();
  await dialog.getByLabel("Keep prices for how many hours").fill("a while");
  await button(admin, "Save").click();
  await expect(dialog.getByLabel("Keep prices for how many hours")).toHaveAttribute(
    "aria-invalid",
    "true",
  );
  await button(admin, "Cancel").click();
  await expect(dialog).toHaveCount(0);
});

test("the usage of a provider is measured against its quota", async ({ as }) => {
  const admin = await as("admin");
  await admin.goto("/admin/price-providers");
  const digikey = row(admin, "DigiKey");
  await expect(digikey).toContainText("132 of 1,000");
  await expect(row(admin, "Octopart")).toContainText("parts this month");

  // Every bar says what it stands for, and the button leads to all of them.
  const bars = button(admin, "Usage of DigiKey in the last 30 days");
  const { width } = (await bars.boundingBox()) ?? { width: 0 };
  await bars.hover({ position: { x: width - 2, y: 2 } });
  await expect(admin.getByText(/^\d+ \w+ \d{4}: 132 used$/)).toBeVisible();
  await bars.hover({ position: { x: width - 7, y: 2 } });
  await expect(admin.getByText(/^\d+ \w+ \d{4}: 1,000 used$/)).toBeVisible();
  await bars.click();
  const dialog = admin.getByRole("dialog");
  await expect(dialog.getByRole("term")).toHaveCount(30);
  await expect(dialog.getByRole("definition").first()).toHaveText("132");
  await admin.keyboard.press("Escape");

  await button(admin, "Edit DigiKey").click();
  const quota = dialog.getByLabel(/^Quota of requests per day/);
  await quota.fill("a lot");
  await button(admin, "Save").click();
  await expect(quota).toHaveAttribute("aria-invalid", "true");
  for (const [entered, shown] of [
    ["", "132"],
    ["2,500", "132 of 2,500"],
    ["1000", "132 of 1,000"],
  ] as const) {
    if (!(await dialog.isVisible())) await button(admin, "Edit DigiKey").click();
    await quota.fill(entered);
    await button(admin, "Save").click();
    await expect(dialog).toHaveCount(0);
    await expect(digikey.getByRole("cell", { name: "today" })).toHaveText(`${shown}requests today`);
  }
});

test("costs are shown in the default currency", async ({ as }) => {
  const admin = await as("admin");
  const rates = admin.getByRole("table", { name: "Exchange rates" });
  const choose = async (currency: string) => {
    await admin.goto("/admin/currency");
    await button(admin, "Change the default currency").click();
    await admin.getByLabel("Show all costs in").selectOption(currency);
    await button(admin, "Save").click();
    await expect(admin.getByText(`Costs are now shown in ${currency}.`)).toBeVisible();
    await expect(rates).toContainText(`1 ${currency} is`);
  };
  await choose("USD");
  await expect(row(admin, "EUR")).toContainText("0.92302"); // 1 ÷ 1.0834
  await admin.goto("/products");
  await admin.getByRole("link", { name: "MV 10" }).click();
  await admin.getByRole("link", { name: "Cost" }).click();
  await expect(admin.getByRole("table").first()).toContainText("USD");
  await choose("EUR");
});
