import type { Page } from "@playwright/test";
import { button, csv, drawing, expect, heading, row, test, unique } from "./test";

async function newProduct(page: Page, name: string) {
  await page.goto("/products/new");
  await page.getByLabel("Name").fill(name);
  await button(page, "Create").click();
  await expect(heading(page, name)).toBeVisible();
}

test("a product gets its PCBs, other parts and a picture", async ({ as }) => {
  const ada = await as("ada");
  const name = unique("Rack");
  await newProduct(ada, name);
  const dialog = ada.getByRole("dialog");

  await button(ada, "Add a PCB").click();
  await dialog.getByLabel("PCB").selectOption({ label: "Gate driver" });
  await dialog.getByLabel("How many in one product").fill("2");
  await button(ada, "Add").click();
  await expect(dialog).toHaveCount(0);
  await expect(row(ada, "Gate driver")).toContainText("2");

  await button(ada, "Add a part").click();
  await dialog.getByLabel("Part number").fill("1301");
  await ada.getByRole("option", { name: /1301-001/ }).click();
  await button(ada, "Add").click();
  await expect(dialog).toHaveCount(0);
  await expect(row(ada, "1301-001")).toBeVisible();

  await button(ada, "Change the quantity of 1301-001").click();
  await dialog.getByLabel("How many in one product").fill("4");
  await dialog.getByLabel("Reason").fill("One for every side");
  await button(ada, "Save").click();
  await expect(dialog).toHaveCount(0);
  await expect(row(ada, "1301-001")).toContainText("4");

  await button(ada, "Add a picture").click();
  await dialog.getByLabel("New picture").setInputFiles(await drawing(ada, 900, 600));
  await button(ada, "Save").click();
  await expect(dialog).toHaveCount(0);
  const picture = ada.getByRole("img", { name: `${name}, open in full size` });
  await expect(picture).toHaveJSProperty("naturalWidth", 900);

  await button(ada, "Remove 1301-001").click();
  await dialog.getByLabel("Reason").fill("Comes with the housing");
  await button(ada, "Remove").click();
  await expect(row(ada, "1301-001")).toHaveCount(0);

  await ada.getByRole("link", { name: "History" }).click();
  await expect(ada.getByText("One for every side")).toBeVisible();
  await expect(ada.getByText("Comes with the housing")).toBeVisible();
});

test("the lifecycle of a product changes with a reason", async ({ as }) => {
  const ada = await as("ada");
  const name = unique("Charger");
  await newProduct(ada, name);
  await ada.getByRole("link", { name: "Edit" }).click();
  await ada.getByLabel("Lifecycle").selectOption("Active");
  await button(ada, "Add the tag Drives").click();
  await ada.getByLabel("What do you change, and why?").fill("The series has started");
  await button(ada, "Save").click();
  await expect(heading(ada, name)).toBeVisible();
  await expect(ada.getByText("Active", { exact: true })).toBeVisible();
  await ada.goto("/products");
  await ada.getByLabel("Tag", { exact: true }).selectOption("Drives");
  await expect(row(ada, name)).toBeVisible();
  await expect(row(ada, "Test bench 1")).toHaveCount(0);
});

test("health and cost look at everything in the product", async ({ as }) => {
  const ada = await as("ada");
  await ada.goto("/products");
  await ada.getByRole("link", { name: "LV 2" }).click();
  await ada.getByRole("link", { name: "Health" }).click();
  const problems = ada.getByRole("table", { name: "Parts that need attention" });
  await expect(problems.getByRole("row").nth(1)).toBeVisible();

  await ada.getByRole("link", { name: "Cost" }).click();
  await expect(ada.getByRole("heading", { name: "Lines for 100" })).toBeVisible();
  await ada.getByLabel("Quantity").fill("2500");
  await expect(ada.getByRole("heading", { name: "Lines for 2,500" })).toBeVisible();
  await expect(ada).toHaveURL(/units=2500/);
  await ada.getByLabel("Quantity").fill("many");
  await expect(ada.getByText(/Enter a whole quantity/)).toBeVisible();
  await ada.getByLabel("Quantity").fill("10");
  await ada.getByLabel("EMS prices").uncheck();
  await expect(ada).toHaveURL(/source=/);
  await expect(ada.getByRole("heading", { name: "Lines for 10" })).toBeVisible();
});

test("offers and price lists are entered and removed again", async ({ as }) => {
  const ada = await as("ada");
  const supplier = unique("EMS");
  const dialog = ada.getByRole("dialog");
  await ada.goto("/parts/1102-002");
  await button(ada, "Enter an offer").click();
  await dialog.getByLabel("Supplier").fill(supplier);
  await dialog.getByLabel("From quantity, row 1").fill("1000");
  await dialog.getByLabel("Price, row 1").fill("0.0042");
  await button(ada, "Add a price").click();
  await dialog.getByLabel("From quantity, row 2").fill("10000");
  await dialog.getByLabel("Price, row 2").fill("0.0031");
  await button(ada, "Save").click();
  await expect(dialog).toHaveCount(0);
  await expect(row(ada, supplier)).toContainText("0.0042");
  await row(ada, supplier).getByRole("link").first().click();
  await expect(heading(ada, `Offer from ${supplier}`)).toBeVisible();
  await button(ada, "Remove").click();
  await dialog.getByLabel("Reason").fill("Entered twice");
  await dialog.getByRole("button", { name: "Remove" }).click();
  await expect(heading(ada, "1102-002")).toBeVisible();
  await expect(row(ada, supplier)).toHaveCount(0);

  // One wrong price refuses the whole list, a number nobody knows is only left out.
  await ada.goto("/price-lists/new");
  await ada.getByLabel("Supplier").fill(supplier);
  await ada.keyboard.press("Tab"); // the supplier is known now, so a list was open
  const list = ada.getByLabel("Price list");
  await list.setInputFiles(csv("list.csv", "KPN,Quantity,Price", "1102-002,100,cheap"));
  await button(ada, "Import").click();
  await expect(ada.getByRole("alert")).toContainText("cheap");
  await list.setInputFiles(
    csv("list.csv", "KPN,Quantity,Price", "1102-002,100,0.01", "9999-123,100,1.50"),
  );
  await button(ada, "Import").click();
  await expect(heading(ada, `Price list from ${supplier}`)).toBeVisible();
  await expect(ada.getByText(/9999-123/)).toBeVisible();
  await expect(row(ada, "1102-002")).toContainText("0.01");
  await button(ada, "Remove").click();
  await dialog.getByLabel("Reason").fill("Only a test");
  await dialog.getByRole("button", { name: "Remove" }).click();
  await expect(heading(ada, "Sustaining")).toBeVisible();
});

test("what was paid for boards stands beside the prices of today", async ({ as }) => {
  const ada = await as("ada");
  const supplier = unique("Assembly");
  const dialog = ada.getByRole("dialog");
  await ada.goto("/pcbs");
  await ada.getByRole("link", { name: "Gate driver" }).click();
  await ada.getByRole("table", { name: "Revisions" }).getByRole("link", { name: "B" }).click();
  await ada.getByRole("link", { name: "Cost" }).click();
  await button(ada, "Enter a purchase").click();
  await dialog.getByLabel("Supplier").fill(supplier);
  await dialog.getByLabel("Number of boards").fill("250");
  await dialog.getByLabel("Paid for one board").fill("31.50");
  await button(ada, "Save").click();
  await expect(dialog).toHaveCount(0);
  await expect(row(ada, supplier)).toContainText("31.50");
  await button(ada, `Remove the purchase from ${supplier}`).click();
  await dialog.getByLabel("Reason").fill("Only a test");
  await dialog.getByRole("button", { name: "Remove" }).click();
  await expect(row(ada, supplier)).toHaveCount(0);
});
