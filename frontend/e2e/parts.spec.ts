import type { Page } from "@playwright/test";
import {
  button,
  complaints,
  drawing,
  everybodyCanUse,
  expect,
  heading,
  openWindow,
  pasteDrawing,
  row,
  test,
  unique,
} from "./test";

/** Creates a resistor and returns its number. */
async function newResistor(page: Page, description: string, how = "Send for approval") {
  await page.goto("/parts/new");
  await page.getByLabel("Organisation").selectOption("Example Power");
  await page.getByLabel("Category").selectOption("1102");
  await page.getByLabel("Description").fill(description);
  await page.getByLabel("Resistance (Ω)").fill("6k8");
  await page.getByLabel("Package").selectOption("0603");
  await button(page, how).click();
  await expect(heading(page, /^1102-\d{3}$/)).toBeVisible();
  return heading(page, /^1102-\d{3}$/).innerText();
}

test("a part goes from the form through the approval", async ({ as }) => {
  const [ada, ben] = [await as("ada"), await as("ben")];
  await ada.goto("/parts?category=1102");
  await ada.getByRole("link", { name: "New part" }).click();
  await expect(heading(ada, "New part")).toBeVisible();
  await expect(ada.getByLabel("Category")).toHaveValue("1102");
  await ada.getByLabel("Organisation").selectOption("Example Power");
  const description = unique("Resistor 6k8");
  await ada.getByLabel("Description").fill(description);
  await ada.getByLabel("Resistance (Ω)").fill("six");
  await ada.getByLabel("Package").selectOption("0603");
  await ada.getByLabel("Send to").selectOption({ label: "Ben Okafor" });
  await ada.getByLabel("Message (optional)").fill("Needed for the next board");
  await button(ada, "Send for approval").click();

  // The server refuses the value, the field says why and nothing that was typed is lost.
  const resistance = ada.getByLabel("Resistance (Ω)");
  await expect(resistance).toHaveAttribute("aria-invalid", "true");
  await expect(resistance).toBeFocused();
  await expect(ada.getByLabel("Description")).toHaveValue(description);
  await resistance.fill("6k8");
  await button(ada, "Send for approval").click();
  await expect(heading(ada, /^1102-\d{3}$/)).toBeVisible();
  await expect(ada.getByText("This part is in review.")).toBeVisible();
  await expect(ada.getByText("6.8 kΩ")).toBeVisible();
  const kpn = await heading(ada, /^1102-\d{3}$/).innerText();

  await ben.goto("/reviews");
  await row(ben, kpn).getByRole("link").first().click();
  await expect(heading(ben, new RegExp(kpn))).toBeVisible();
  await expect(ben.getByText("Needed for the next board")).toBeVisible();
  await button(ben, "Approve").click();
  await expect(heading(ben, "Reviews")).toBeVisible();
  await expect(ben.getByText(/was approved/)).toBeVisible();

  await ada.reload();
  await expect(ada.getByText("This part is in review.")).toHaveCount(0);
  await expect(ada.getByText(/approved on .* by Ben Okafor/)).toBeVisible();
});

test("a new part and its new MPN are prepared and sent in one go", async ({ as }) => {
  const [ada, ben] = [await as("ada"), await as("ben")];
  const kpn = await newResistor(ada, unique("Resistor"), "Save as draft");
  const mpn = unique("RC0603").toUpperCase().replace(" ", "-");
  await button(ada, "Add an MPN").click();
  await ada.getByRole("dialog").getByLabel("MPN").fill(mpn);
  await ada.getByRole("link", { name: `Create ${mpn}` }).click();
  await expect(heading(ada, `New MPN for ${kpn}`)).toBeVisible();
  await expect(ada.getByLabel("MPN", { exact: true })).toHaveValue(mpn);
  await ada.getByLabel("Manufacturer").fill("Yageo");
  await ada.getByLabel("Only allowed for").fill("Prototypes");
  await button(ada, "Add to the part").click();
  await expect(heading(ada, kpn)).toBeVisible();
  await expect(row(ada, mpn)).toContainText("Prototypes");
  await expect(row(ada, mpn)).toContainText("MPN is a draft");

  await ada.getByRole("link", { name: "Review and send" }).click();
  await expect(ada.getByText("MPNs that are drafts are sent for approval")).toBeVisible();
  await button(ada, "Send for approval").click();
  await expect(row(ada, mpn)).toContainText("MPN in review");

  // The MPN has to be approved first. Until then, the part is not in the list of the approver.
  await ben.goto("/reviews");
  await expect(row(ben, mpn)).toBeVisible();
  await expect(row(ben, kpn)).toHaveCount(0);
  await ben.goto(`/parts/${kpn}`);
  await ben.getByRole("link", { name: "Open review" }).first().click();
  await expect(ben.getByText(`Yageo ${mpn} is not approved yet.`)).toBeVisible();
  await expect(button(ben, "Return")).toBeVisible();
  await expect(button(ben, "Approve")).toHaveCount(0);
  await ben.getByRole("link", { name: "MPN in review" }).click();
  await expect(ben.getByText(`Needed for ${kpn}`)).toBeVisible();
  await button(ben, "Approve").click();
  await row(ben, `${kpn} revision 1`).getByRole("link").first().click();
  await button(ben, "Approve").click();
  await expect(ben.getByText(`${kpn} revision 1 was approved.`)).toBeVisible();

  await ada.goto(`/parts/${kpn}`);
  await expect(row(ada, mpn)).toContainText("Approved");
  await expect(row(ada, mpn)).not.toContainText("MPN in review");
});

test("a change is returned, corrected and approved", async ({ as }) => {
  const [ada, ben] = [await as("ada"), await as("ben")];
  const kpn = await newResistor(ada, unique("Resistor"));
  await ben.goto(`/parts/${kpn}`);
  await ben.getByRole("link", { name: "Open review" }).click();
  await button(ben, "Return").click();
  await expect(ben.getByLabel("Comment")).toHaveAttribute("aria-invalid", "true");
  await ben.getByLabel("Comment").fill("Which tolerance?");
  await button(ben, "Return").click();
  await expect(ben.getByText(/was returned/)).toBeVisible();

  await ada.reload();
  await expect(ada.getByText(/Which tolerance\?/)).toBeVisible();
  await ada.getByRole("link", { name: "Edit" }).click();
  await expect(heading(ada, `Edit ${kpn}`)).toBeVisible();
  await ada.getByLabel("Tolerance (%)").fill("1");
  await button(ada, "Send for approval").click();
  await expect(heading(ada, kpn)).toBeVisible();

  await ben.goto(`/parts/${kpn}`);
  await ben.getByRole("link", { name: "Open review" }).click();
  await expect(ben.getByText("Which tolerance?")).toBeVisible();
  await button(ben, "Approve").click();
  await expect(ben.getByText(/was approved/)).toBeVisible();

  // Changing it now needs a reason, and the draft shows what was approved.
  await ada.goto(`/parts/${kpn}/edit`);
  await button(ada, "Save as draft").click();
  await expect(ada.getByLabel("What do you change, and why?")).toBeFocused();
  await ada.getByLabel("What do you change, and why?").fill("Tighter for the divider");
  await button(ada, "Save as draft").click();
  await expect(ada.getByText("Nothing was changed.")).toBeVisible();
  await ada.getByLabel("Tolerance (%)").fill("0.1");
  await button(ada, "Save as draft").click();
  await expect(ada.getByText("Revision 2 is a draft: Tighter for the divider")).toBeVisible();
  await ada.getByRole("link", { name: "Edit" }).click();
  await expect(ada.getByText("Approved: 1")).toBeVisible();

  await ada.goto(`/parts/${kpn}`);
  await ada.getByRole("link", { name: "Review and send" }).click();
  await expect(ada.getByRole("heading", { name: "Compared with revision 1" })).toBeVisible();
  await button(ada, "Discard").click();
  await ada.getByLabel("Why is it no longer needed?").fill("The old one is good enough");
  await ada.getByRole("dialog").getByRole("button", { name: "Discard" }).click();
  await expect(openWindow(ada)).toHaveCount(0);
  await ada.goto(`/parts/${kpn}/history`);
  await expect(row(ada, "Discarded")).toBeVisible();
  await expect(ada.getByText("The old one is good enough").first()).toBeVisible();
});

test("a discarded part leaves the list, and its number can be used again", async ({ as }) => {
  const ada = await as("ada");
  const description = unique("Resistor");
  const kpn = await newResistor(ada, description, "Save as draft");
  await ada.getByRole("link", { name: "Review and send" }).click();
  await button(ada, "Discard").click();
  await ada.getByLabel("Why is it no longer needed?").fill("We have it already");
  await ada.getByRole("dialog").getByRole("button", { name: "Discard" }).click();
  await expect(openWindow(ada)).toHaveCount(0);

  await ada.goto("/parts");
  await ada.getByLabel("Number, description, MPN").fill(description);
  await expect(ada.getByText("No part matches.")).toBeVisible();
  await ada.getByLabel("Status").selectOption({ label: "Discarded" });
  await expect(row(ada, kpn)).toContainText("Discarded");
  await row(ada, kpn).getByRole("link").first().click();
  const why = "This part was discarded by Ada Lindqvist: We have it already";
  await expect(ada.getByText(why)).toBeVisible();
  await expect(button(ada, "Add an MPN")).toHaveCount(0);

  await ada.getByRole("link", { name: "Edit" }).click();
  await ada.getByLabel("What do you change, and why?").fill("Needed after all");
  await button(ada, "Save as draft").click();
  await expect(ada.getByText(/This part is a draft/)).toBeVisible();
  await expect(ada.getByText(why)).toHaveCount(0);
});

test("what somebody writes in a review can have images", async ({ as }) => {
  const [ada, ben] = [await as("ada"), await as("ben")];
  const kpn = await newResistor(ada, unique("Resistor"));
  await ben.goto(`/parts/${kpn}`);
  await ben.getByRole("link", { name: "Open review" }).click();
  const comment = ben.getByLabel("Comment");
  await pasteDrawing(comment, 1600, 900);
  await ben.locator("input[type=file]").setInputFiles(await drawing(ben, 300, 200));
  const added = ben.getByRole("list", { name: "Images" }).getByRole("listitem");
  await expect(added).toHaveCount(2);
  await button(ben, "Remove image 2").click();
  await expect(added).toHaveCount(1);
  await button(ben, "Comment").click(); // without a word
  await expect(added).toHaveCount(0);
  await expect(ben.getByRole("link", { name: "1 of 1, open in full size" })).toBeVisible();

  // Somebody has only renamed this GIF.
  const gif = "R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";
  const renamed = { name: "a.png", mimeType: "image/png", buffer: Buffer.from(gif, "base64") };
  await ben.locator("input[type=file]").setInputFiles(renamed);
  await comment.fill("The pads are too small");
  await button(ben, "Return").click();
  await expect(ben.getByText("Image 1: Choose a JPEG, PNG or WebP picture.")).toBeVisible();
  await expect(comment).toBeFocused();
  await button(ben, "Remove image 1").click();
  await pasteDrawing(comment, 900, 600);
  await button(ben, "Return").click();
  await expect(ben.getByText(/was returned/)).toBeVisible();

  await ada.goto(`/parts/${kpn}`);
  await ada.getByRole("link", { name: "Review and send" }).click();
  await expect(ada.getByText("The pads are too small", { exact: true })).toBeVisible();
  const images = ada.getByRole("link", { name: "1 of 1, open in full size" });
  await expect(images).toHaveCount(2);
  const preview = images.first().getByRole("img");
  await expect(preview).toHaveJSProperty("naturalWidth", 640);
  const opening = ada.waitForEvent("popup");
  await images.first().click();
  const full = await opening;
  const wrong = complaints(full);
  await expect(full.locator("img")).toHaveJSProperty("naturalWidth", 1600);
  expect(wrong).toEqual([]);
});

test("a part is found by its MPN too", async ({ as }) => {
  const dana = await as("dana");
  await dana.goto("/parts/1102-001");
  const listed = dana.getByRole("table", { name: "MPNs" }).getByRole("row").nth(1);
  const mpn = await listed.getByRole("link").first().innerText();
  await dana.goto("/parts");
  await dana.getByLabel("Number, description, MPN").fill(mpn.toLowerCase());
  await expect(row(dana, "1102-001")).toBeVisible();
  await expect(dana.getByText("1 part", { exact: true })).toBeVisible();
});

test("the list keeps its filters in the address", async ({ as }) => {
  const dana = await as("dana");
  await dana.goto("/parts");
  await dana.getByRole("link", { name: /^Resistors/ }).click();
  await dana.getByLabel("Resistance (Ω)").fill("4k7..22k");
  await expect(row(dana, "1102-001")).toHaveCount(0);
  await expect(row(dana, "Resistor 10k 1% 0603")).toBeVisible();
  const resistance = dana.getByRole("columnheader", { name: "Resistance" });
  await resistance.getByRole("button").click();
  await expect(resistance).toHaveAttribute("aria-sort", "ascending");
  await resistance.getByRole("button").click();
  await expect(resistance).toHaveAttribute("aria-sort", "descending");
  await expect(dana).toHaveURL(/sort=-/);
  const first = dana.getByRole("row").nth(1);
  await expect(first).toContainText("22 kΩ");
  await dana.reload();
  await expect(first).toContainText("22 kΩ");
  await expect(dana.getByLabel("Resistance (Ω)")).toHaveValue("4k7..22k");
  await first.getByRole("link").click();
  await expect(heading(dana, "1102-009")).toBeVisible();
  await dana.goBack();
  await expect(first).toContainText("22 kΩ");
});

test("a part that should not be used any more names its replacement", async ({ as }) => {
  const ada = await as("ada");
  const kpn = await newResistor(ada, unique("Old resistor"), "Save as draft");
  await button(ada, "Do not use any more").click();
  const dialog = ada.getByRole("dialog");
  await dialog.getByLabel("Replaced by").fill("Resistor 10k 1%");
  await ada.getByRole("option", { name: /1102-008/ }).click();
  await expect(dialog.getByLabel("Replaced by")).toHaveValue("1102-008");
  await dialog.getByLabel("Reason").fill("Twice the same");
  await button(ada, "Do not use").click();
  await expect(dialog).toHaveCount(0);
  await expect(ada.getByText("Do not use, replaced by 1102-008")).toBeVisible();
  await button(ada, "Use again").click();
  await dialog.getByLabel("Reason").fill("Needed after all");
  await dialog.getByRole("button", { name: "Use again" }).click();
  await expect(ada.getByText("Do not use, replaced by")).toHaveCount(0);
  expect(kpn).toMatch(/^1102-/);
});

test("where used starts with what is current", async ({ as }) => {
  const dana = await as("dana");
  await dana.goto("/parts/2101-001");
  const boards = dana
    .getByRole("table", { name: "Where used" })
    .getByRole("row", { name: /^Gate driver/ });
  await expect(boards).toHaveCount(1);
  await expect(boards).toContainText("MV 10");
  await expect(boards).not.toContainText("Test bench 1");
  await dana.getByLabel("With 1 discontinued product").check();
  await expect(boards).toContainText("Test bench 1");
  await dana.getByLabel("With 1 replaced revision").check();
  await expect(boards).toHaveCount(2);
  await dana.reload();
  await expect(boards).toHaveCount(2);
});

test("nobody loses typed text by accident", async ({ as }) => {
  const ada = await as("ada");
  await ada.goto("/parts/new");
  await ada.getByLabel("Organisation").selectOption("Example Power");
  await ada.getByLabel("Category").selectOption("1102");
  await ada.getByLabel("Description").fill("Half a description");
  await ada.getByRole("link", { name: "Products" }).click();
  await expect(ada.getByRole("dialog", { name: "Leave without saving?" })).toBeVisible();
  await button(ada, "Stay").click();
  await expect(ada.getByLabel("Description")).toHaveValue("Half a description");
  await ada.getByRole("link", { name: "Products" }).click();
  await button(ada, "Leave").click();
  await expect(heading(ada, "Products")).toBeVisible();
});

test("the search finds a part from every page", async ({ as }) => {
  const dana = await as("dana");
  const search = async (text: string) => {
    await dana.keyboard.press("ControlOrMeta+k");
    await expect(dana.getByRole("combobox")).toBeFocused(); // nobody types within that moment
    await dana.keyboard.type(text);
  };
  await dana.goto("/products");
  await expect(heading(dana, "Products")).toBeVisible();
  await search("1102-008");
  await dana.keyboard.press("Enter"); // before the answer is there, as a scanner does
  await expect(heading(dana, "1102-008")).toBeVisible();

  await search("gate driver");
  // A name that fits completely comes first, whatever kind of thing it is.
  await expect(dana.getByRole("option").first()).toContainText("Drives two half bridges");
  await dana.getByRole("option", { name: "Show all results" }).click();
  await expect(heading(dana, "Search")).toBeVisible();
  await dana.getByRole("searchbox").press("Enter");
  await expect(heading(dana, "Gate driver")).toBeVisible();
});

test("a dialog does not move on to the part that the search opens", async ({ as }) => {
  const ada = await as("ada");
  await ada.goto("/parts/1102-011");
  await button(ada, "Add an MPN").click();
  await expect(openWindow(ada)).toBeVisible();
  await ada.keyboard.press("Control+k");
  await expect(ada.getByRole("combobox", { name: "Search parts, MPNs" })).toBeFocused();
  await ada.keyboard.type("2101-001");
  await ada.keyboard.press("Enter");
  await expect(heading(ada, "2101-001")).toBeFocused();
  await expect(ada.getByRole("dialog")).toHaveCount(0);
});

test("the search stays open while its hits go to new tabs", async ({ as }) => {
  const dana = await as("dana");
  await dana.goto("/products");
  await button(dana, "Search").click();
  await dana.keyboard.type("gate driver");
  const hit = dana.getByRole("option", { name: "Drives two half bridges" });
  await expect(hit).toBeVisible();
  await everybodyCanUse(dana, "the search");
  const opening = dana.context().waitForEvent("page");
  await hit.click({ modifiers: ["ControlOrMeta"] });
  await expect(heading(await opening, "Gate driver")).toBeVisible();
  await expect(hit).toBeVisible();
  await hit.click();
  await expect(heading(dana, "Gate driver")).toBeVisible();
  await expect(hit).toHaveCount(0);
});
