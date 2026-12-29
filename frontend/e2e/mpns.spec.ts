import { button, expect, heading, openWindow, row, test, unique } from "./test";

test("a new MPN is checked, approved and used for a part", async ({ as }) => {
  const [ada, ben] = [await as("ada"), await as("ben")];
  const mpn = unique("RT0603").toUpperCase().replace(" ", "-");
  await ada.goto(`/mpns/new?mpn=${mpn}`);
  await expect(ada.getByLabel("MPN", { exact: true })).toHaveValue(mpn);
  await ada.getByLabel("Manufacturer").fill("Yageo Components");
  await ada.getByLabel("RoHS").selectOption("Compliant");
  await ada.getByLabel("Status").selectOption("Active");
  await ada.getByLabel("Where did you check?").fill("Website of the manufacturer");
  await button(ada, "Send for approval").click();

  // Yageo is known, so a name that looks like it is probably not a new manufacturer.
  await expect(ada.getByLabel("This is correct")).toBeVisible();
  await button(ada, "Use Yageo").click();
  await expect(ada.getByLabel("Manufacturer")).toHaveValue("Yageo");
  await button(ada, "Send for approval").click();
  await expect(heading(ada, mpn)).toBeVisible();

  await ben.goto("/reviews");
  await row(ben, mpn).getByRole("link").first().click();
  await expect(ben.getByText("Website of the manufacturer")).toBeVisible();
  await button(ben, "Approve").click();
  await expect(ben.getByText(/was approved/)).toBeVisible();

  await ada.goto("/parts/1102-010");
  await button(ada, "Add an MPN").click();
  await ada.getByRole("dialog").getByLabel("MPN").fill(mpn.toLowerCase());
  await ada.getByRole("option", { name: new RegExp(mpn) }).click();
  await ada.getByLabel("Only allowed for").fill("Revision B");
  await button(ada, "Add").click();
  await expect(openWindow(ada)).toHaveCount(0);
  await expect(row(ada, mpn)).toContainText("In review");
  await expect(row(ada, mpn)).toContainText("Revision B");

  await ben.goto("/reviews");
  await row(ben, `${mpn} for 1102-010`).getByRole("link").first().click();
  await expect(ben.getByRole("heading", { name: "Other MPNs of this part" })).toBeVisible();
  await button(ben, "Approve").click();
  await expect(ben.getByText(/was approved/)).toBeVisible();
  await ada.reload();
  await expect(row(ada, mpn)).toContainText("Approved");

  // Only somebody who may approve it may also end the approval.
  await expect(button(ada, `Remove Yageo ${mpn} for 1102-010`)).toHaveCount(0);
  await ben.goto("/parts/1102-010");
  await button(ben, `Remove Yageo ${mpn} for 1102-010`).click();
  await ben.getByRole("dialog").getByLabel("Reason").fill("Only a test");
  await ben.getByRole("dialog").getByRole("button", { name: "Remove" }).click();
  await expect(row(ben, mpn)).toHaveCount(0);
});

test("the status of an MPN needs a source", async ({ as }) => {
  const chris = await as("chris");
  await chris.goto("/mpns?q=1935174");
  await row(chris, "1935174").getByRole("link").first().click();
  await expect(heading(chris, "1935174")).toBeVisible();
  await button(chris, "Enter a status check").click();
  const dialog = chris.getByRole("dialog");
  await dialog.getByLabel("Status").selectOption("Last time buy");
  await dialog.getByLabel("Where did you check?").fill("Notice of the manufacturer");
  await dialog.getByLabel("Last order date").fill("2027-06-30");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(chris.getByText(/Last time buy/).first()).toBeVisible();
  await expect(chris.getByText(/30 Jun 2027/).first()).toBeVisible();
  await chris.getByRole("link", { name: "History" }).click();
  await expect(chris.getByText("Notice of the manufacturer").first()).toBeVisible();
});

test("details of an approved MPN change with a reason, its name never", async ({ as }) => {
  const ada = await as("ada");
  await ada.goto("/mpns?q=61300611121");
  await row(ada, "61300611121").getByRole("link").first().click();
  await ada.getByRole("link", { name: "Edit" }).click();
  await expect(heading(ada, "Edit 61300611121")).toBeVisible();
  await expect(ada.getByLabel("Manufacturer")).toHaveCount(0);
  await ada.getByLabel("Address of the datasheet").fill("https://example.com/61300611121.pdf");
  await ada.getByLabel("What do you change, and why?").fill("Datasheet was missing");
  await button(ada, "Save").click();
  await expect(heading(ada, "61300611121")).toBeVisible();
  await expect(ada.getByRole("link", { name: /Datasheet/ })).toHaveAttribute(
    "href",
    "https://example.com/61300611121.pdf",
  );
});

test("other spellings lead to the same manufacturer", async ({ as }) => {
  const [ada, ben] = [await as("ada"), await as("ben")];
  await ben.goto("/manufacturers?q=Phoenix");
  await ben.getByRole("link", { name: "Phoenix Contact" }).click();
  await button(ben, "Change the name or add a spelling").click();
  const spelling = unique("PHOENIX CONTACT GmbH");
  await ben.getByLabel("Another spelling").fill(spelling);
  await ben.getByRole("dialog").getByLabel("Reason").fill("So a distributor writes it");
  await button(ben, "Save").click();
  await expect(row(ben, spelling)).toBeVisible();
  await ada.goto("/manufacturers");
  await ada.getByRole("searchbox").fill(spelling);
  await expect(ada.getByRole("link", { name: "Phoenix Contact" })).toBeVisible();
});
