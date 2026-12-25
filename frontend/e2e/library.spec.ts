import { button, expect, heading, row, signIn, test, unique } from "./test";

test("an administrator sets up a category and reserves numbers in it", async ({ as }) => {
  const [admin, chris] = [await as("admin"), await as("chris")];
  const dialog = admin.getByRole("dialog");
  await admin.goto("/admin/categories");
  await admin.getByRole("link", { name: "New category" }).click();
  await admin.getByLabel("Code").fill("1401");
  await admin.getByLabel("Name").fill("Diodes");
  await button(admin, "Create").click();
  await expect(heading(admin, "1401 Diodes")).toBeVisible();

  await button(admin, "Add a parameter").click();
  await dialog.getByLabel("Name").fill("Reverse voltage");
  await dialog.getByLabel("Unit").fill("V");
  await dialog.getByLabel("Every part needs a value").check();
  await button(admin, "Save").click();
  await expect(dialog).toHaveCount(0);
  await button(admin, "Add a parameter").click();
  await dialog.getByLabel("Name").fill("Package");
  await dialog.getByLabel("Kind").selectOption("Choice from a list");
  await dialog.getByLabel("Choices").fill("SOD-123\nSMA");
  await button(admin, "Save").click();
  await expect(dialog).toHaveCount(0);
  await expect(row(admin, "Reverse voltage")).toContainText("V");

  await admin.goto("/admin/organisations");
  await admin.getByRole("link", { name: "Example Power" }).click();
  await button(admin, "Reserve numbers").click();
  await dialog.getByLabel("Category").selectOption("1401");
  await dialog.getByLabel("First number").fill("1");
  await dialog.getByLabel("Last number").fill("50");
  await dialog.getByLabel("What are they for?").fill("The old drawings");
  await button(admin, "Reserve").click();
  await expect(dialog).toHaveCount(0);
  await expect(row(admin, "The old drawings")).toContainText("1401-001 to 1401-050");

  // Other people use the categories, but do not change them.
  await chris.goto("/admin/categories");
  await expect(heading(chris, "Not allowed")).toBeVisible();

  // The next free number comes after the reserved ones, and an old one can still be entered.
  await chris.goto("/parts/new?category=1401");
  await chris.getByLabel("Organisation").selectOption("Example Power");
  await expect(chris.getByText(/probably 1401-051/)).toBeVisible();
  await button(chris, "It already has a number").click();
  await chris.getByLabel("Part number").fill("1401-007");
  await chris.getByLabel("Description").fill("Schottky diode 40 V");
  await chris.getByLabel("Reverse voltage (V)").fill("40");
  await chris.getByLabel("Package").selectOption("SMA");
  await button(chris, "Save as draft").click();
  await expect(heading(chris, "1401-007")).toBeVisible();
  await expect(chris.getByText("40 V", { exact: true })).toBeVisible();

  // A category that is closed for new parts is not offered any more.
  await admin.goto("/admin/categories/1401");
  await button(admin, "Edit").click();
  await dialog.getByLabel("New parts can be created in it").uncheck();
  await button(admin, "Save").click();
  await expect(dialog).toHaveCount(0);
  const ada = await as("ada");
  await ada.goto("/parts/new");
  await expect(ada.getByRole("option", { name: /Resistors/ })).toBeAttached();
  await expect(ada.getByRole("option", { name: /Diodes/ })).toHaveCount(0);
});

test("every organisation numbers its parts in its own way", async ({ as }) => {
  const [admin, ada] = [await as("admin"), await as("ada")];
  const name = unique("Example Filters");
  const start = unique("F").replace(" ", "-");
  await admin.goto("/admin/organisations");
  await button(admin, "New organisation").click();
  const dialog = admin.getByRole("dialog");
  await dialog.getByLabel("Name").fill(name);
  const pattern = dialog.getByLabel("Pattern for new numbers (optional)");
  await pattern.fill(`${start}-?`);
  await button(admin, "Create").click();
  await expect(pattern).toHaveAttribute("aria-invalid", "true");
  await pattern.fill(`${start}-###`);
  await expect(dialog.getByText(`The first one is ${start}-001.`)).toBeVisible();
  await button(admin, "Create").click();
  await expect(heading(admin, name)).toBeVisible();

  await ada.goto("/parts/new?category=1102");
  await ada.getByLabel("Organisation").selectOption(name);
  await expect(ada.getByText(`probably ${start}-001`)).toBeVisible();
  // Entering numbers by hand is a right of its own where PartStudio issues them.
  await expect(button(ada, "It already has a number")).toHaveCount(0);
  await ada.getByLabel("Description").fill("Resistor of the filters");
  await ada.getByLabel("Resistance (Ω)").fill("22");
  await ada.getByLabel("Package").selectOption("0805");
  await button(ada, "Save as draft").click();
  await expect(heading(ada, `${start}-001`)).toBeVisible();

  // The list can be narrowed to one organisation, and the next form remembers it.
  await ada.getByRole("link", { name, exact: true }).click();
  await expect(heading(ada, "Parts")).toBeVisible();
  await expect(ada.getByRole("row")).toHaveCount(2);
  await expect(row(ada, `${start}-001`)).toBeVisible();
  await ada.goto("/parts/new");
  await expect(ada.getByLabel("Organisation").locator("option:checked")).toHaveText(name);
});

test("a part with an old number has a link that stays", async ({ as, page }) => {
  const [ada, ben] = [await as("ada"), await as("ben")];
  const kpn = unique("R0805-1K/1%");
  await ada.goto("/parts/new?category=1102");
  await ada.getByLabel("Organisation").selectOption("Example Sensors");
  await ada.getByLabel("Part number").fill("r0603-49k9-1");
  await ada.getByLabel("Description").fill("Resistor 1k 1% 0805");
  await ada.getByLabel("Resistance (Ω)").fill("1k");
  await ada.getByLabel("Package").selectOption("0805");
  await button(ada, "Save as draft").click();
  await expect(ada.getByText(/R0603-49K9-1 already exists/)).toBeVisible();
  await ada.getByLabel("Part number").fill(`${kpn} typo`);
  await button(ada, "Save as draft").click();
  await expect(heading(ada, `${kpn} typo`)).toBeVisible();

  // The number can be corrected until somebody approves the part, so there is no link yet.
  await expect(button(ada, "Copy link")).toHaveCount(0);
  await ada.getByRole("link", { name: "Edit" }).click();
  await ada.getByLabel("Part number").fill(kpn);
  await expect(ada.getByText(/do not find the part any more/)).toBeVisible();
  await button(ada, "Send for approval").click();
  await expect(heading(ada, kpn)).toBeVisible();
  await ben.goto(ada.url());
  await ben.getByRole("link", { name: "Open review" }).click();
  await expect(ben.getByText(/The approval makes it final/)).toBeVisible();
  await button(ben, "Approve").click();
  await expect(ben.getByText(/was approved/)).toBeVisible();

  await ada.reload();
  await ada.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  await button(ada, "Copy link").click();
  await expect(ada.getByText("The link was copied. It never changes.")).toBeVisible();
  const link = await ada.evaluate(() => navigator.clipboard.readText());

  // Somebody opens it from an EDA tool and has to sign in first.
  await page.goto(link);
  await signIn(page, "dana");
  await expect(heading(page, kpn)).toBeVisible();
  // Some tools put the number into the address as it is.
  await page.goto("/parts/c0805-1u/25");
  await expect(heading(page, "C0805-1U/25")).toBeVisible();
});

test("parts that need attention lead to what helps", async ({ as }) => {
  const ada = await as("ada");
  await ada.goto("/sustaining");
  const lost = ada.getByRole("table", { name: "Parts with discontinued MPNs" });
  await expect(lost.getByRole("row").nth(1)).toBeVisible();
  await lost.getByRole("link").first().click();
  await expect(heading(ada, /^\d{4}-\d{3}$/)).toBeVisible();
});
