/** Symbols, footprints and 3D models: from the files of an engineer to the parts that use them. */
import { zstdDecompressSync } from "node:zlib";
import type { Locator, Page } from "@playwright/test";
import { button, expect, heading, row, test, unique } from "./test";

type Files = { name: string; mimeType: string; buffer: Buffer }[];

const file = (name: string, content: string | Buffer) => ({
  name,
  mimeType: "application/octet-stream",
  buffer: Buffer.from(content),
});

/** What the library has under this name, as KiCad would save it on the computer of an engineer. */
async function files(page: Page, known: string, name = known): Promise<Files> {
  const found = await (await page.request.get(`/api/v1/library?q=${known}`)).json();
  const item = found.items.find((one: { name: string }) => one.name === known);
  const address = `/api/v1/cad-versions/${item.version}/file`;
  const text = await (await page.request.get(address)).text();
  const renamed = text.replaceAll(known, name);
  if (item.kind === "symbol") return [file(`${name}.kicad_sym`, renamed)];

  // PartStudio has put the 3D model into the footprint. At first it is a file beside it.
  const inside = /\t\(embedded_files[\s\S]*?\|([\s\S]*?)\|[\s\S]*?\n\t\)\n/;
  const model = Buffer.from(renamed.match(inside)?.[1]?.replace(/\s/g, "") ?? "", "base64");
  const footprint = renamed.replace(inside, "").replace("kicad-embed://", "C:/models/");
  return [
    file(`${name}.kicad_mod`, footprint),
    file(`${name}.step`, zstdDecompressSync(new Uint8Array(model))),
  ];
}

/** Chooses files in the window that this button opens. */
async function choose(page: Page, name: string, chosen: Files) {
  const opened = page.waitForEvent("filechooser");
  await button(page, name).click();
  await (await opened).setFiles(chosen);
}

/** The part of a page under this title. */
function section(page: Page, title: string) {
  return page.locator("section", { has: page.getByRole("heading", { level: 2, name: title }) });
}

/** An address that cannot be shown leaves an empty picture. */
async function drawn(picture: Locator) {
  const width = () => picture.evaluate((image: HTMLImageElement) => image.naturalWidth);
  await expect.poll(width).toBeGreaterThan(0);
}

/** Creates a resistor and returns its number. */
async function newResistor(page: Page, how = "Save as draft"): Promise<string> {
  await page.goto("/parts/new");
  await page.getByLabel("Organisation").selectOption("Example Power");
  await page.getByLabel("Category").selectOption("1102");
  await page.getByLabel("Description").fill(unique("Resistor 6k8"));
  await page.getByLabel("Resistance (Ω)").fill("6k8");
  await page.getByLabel("Package").selectOption("0603");
  await button(page, how).click();
  await expect(heading(page, /^1102-\d{3}$/)).toBeVisible();
  return heading(page, /^1102-\d{3}$/).innerText();
}

test("a new part is approved together with its CAD data", async ({ as }) => {
  const [ada, ben] = [await as("ada"), await as("ben")];
  const kpn = await newResistor(ada);
  const name = unique("R_0603").replace(" ", "_");
  const [footprint, model] = await files(ada, "R_0603", name);
  if (!footprint || !model) throw new Error("The example has no such footprint.");
  const cad = section(ada, "CAD data");

  // Without its 3D model the footprint is not complete.
  await choose(ada, "Upload files", [...(await files(ada, "R")), footprint]);
  await expect(ada.getByRole("alert")).toContainText(`uses the 3D model ${name}.step`);
  await choose(ada, "Upload files", [...(await files(ada, "R")), footprint, model]);
  await expect(cad.getByText("This is sent and approved together with the part.")).toBeVisible();
  await drawn(cad.getByRole("img", { name: "Drawing of R, enlarge" }));
  await drawn(cad.getByRole("img", { name: `Drawing of ${name}, enlarge` }));
  await expect(cad.getByText("2 pads, SMD, courtyard")).toBeVisible();
  await expect(cad.getByText("6.8 kΩ")).toBeVisible();
  // The worker makes the 3D view, and the page notices it.
  await expect(cad.getByRole("img", { name: `3D view of ${name}` })).toBeVisible({
    timeout: 30_000,
  });
  await expect(cad.locator("canvas")).toBeVisible();

  await ada.getByRole("link", { name: "Review and send" }).click();
  await ada.getByLabel("Send to").selectOption({ label: "Ben Okafor" });
  await button(ada, "Send for approval").click();
  await expect(ada.getByText(/^Sent by Ada Lindqvist/)).toBeVisible();

  await ben.goto(`/parts/${kpn}`);
  await ben.getByRole("link", { name: "Open review" }).click();
  const seen = section(ben, "CAD data");
  await drawn(seen.getByRole("img", { name: `Drawing of ${name}, enlarge` }));
  await expect(seen.getByText("In the library")).toHaveCount(1); // the symbol
  await expect(seen.getByText("New", { exact: true })).toHaveCount(1);
  await button(ben, "Approve").click();
  await expect(ben.getByText(/was approved/)).toBeVisible();

  // Everybody can use the footprint now.
  await ada.goto(`/library?q=${name}`);
  await expect(row(ada, name)).toContainText("Approved");
  await ada.getByRole("link", { name }).click();
  await expect(heading(ada, name)).toBeVisible();
  await expect(ada.getByRole("table", { name: "Parts that use it" })).toContainText(kpn);
  await expect(ada.getByRole("table", { name: "Versions" })).toContainText(`CAD data of ${kpn}`);
});

test("an approved part gets its CAD data later", async ({ as }) => {
  const [ada, ben] = [await as("ada"), await as("ben")];
  const kpn = await newResistor(ada, "Send for approval");
  await ben.goto(`/parts/${kpn}`);
  await ben.getByRole("link", { name: "Open review" }).click();
  await button(ben, "Approve").click();
  await expect(ben.getByText(/was approved/)).toBeVisible();

  await ada.reload();
  const [cad, window] = [section(ada, "CAD data"), ada.getByRole("dialog")];
  await choose(ada, "Upload files", await files(ada, "CAN_transceiver"));
  await button(ada, "Edit").click();
  await window.getByLabel("Footprint").fill("0603");
  await ada.getByRole("option", { name: /^R_0603 / }).click();
  await window.getByLabel("Value").fill("TJA1044");
  await button(ada, "Save").click();
  await expect(window).toHaveCount(0);
  const problem = "The footprint has no pad for the pins 3, 4, 5, 6, 7, 8.";
  await expect(cad.getByText(problem)).toBeVisible();

  // Something that cannot work is not sent.
  await cad.getByRole("link", { name: "Review and send" }).click();
  await expect(heading(ada, `CAD data of ${kpn}`)).toBeVisible();
  await button(ada, "Send for approval").click();
  await expect(ada.getByRole("alert")).toContainText(problem);
  await button(ada, "Edit").click();
  await window.getByLabel("Footprint").fill("SOIC 8");
  await ada.keyboard.press("Enter");
  await expect(window.getByText("The library has no footprint SOIC 8.")).toBeVisible();
  await window.getByLabel("Footprint").fill("soic-8"); // nobody has to choose it from the list
  await ada.keyboard.press("Enter");
  await expect(window).toHaveCount(0);
  await expect(ada.getByText("In the library")).toHaveCount(2);
  await button(ada, "Send for approval").click();
  await expect(ada.getByText(/^Sent by Ada Lindqvist/)).toBeVisible();

  await ben.goto(ada.url());
  await expect(ben.getByText("TJA1044")).toBeVisible();
  await button(ben, "Approve").click();
  await expect(ben.getByText(/was approved/)).toBeVisible();
  await ada.goto(`/parts/${kpn}`);
  await expect(cad.getByText("TJA1044")).toBeVisible();
  await expect(cad.getByRole("link", { name: "Review and send" })).toHaveCount(0);
});

test("a new version is valid for all parts that use it", async ({ as }) => {
  const [chris, ben] = [await as("chris"), await as("ben")];
  await chris.goto("/library?q=SOT-223");
  await chris.getByRole("link", { name: "SOT-223", exact: true }).click();
  const [footprint, model] = await files(chris, "SOT-223");
  if (!footprint || !model) throw new Error("The example has no such footprint.");
  const description = unique("Three pins and a tab");
  const changed = String(footprint.buffer).replace(/\(descr "[^"]*"\)/, `(descr "${description}")`);
  await button(chris, "Upload a new version").click();
  await chris.getByLabel("What is new").fill(`Description: ${description}`);
  await choose(chris, "Choose files", [file("SOT-223.kicad_mod", changed), model]);
  await button(chris, "Upload").click();
  await expect(heading(chris, `Description: ${description}`)).toBeVisible();
  await expect(chris.getByText(/^New version \d+$/)).toBeVisible();
  await expect(chris.getByText(/^Before: version \d+$/)).toBeVisible();
  await expect(chris.getByRole("link", { name: "1 part uses it" })).toBeVisible();
  await button(chris, "Send for approval").click();
  await expect(chris.getByText(/^Sent by Chris Moreau/)).toBeVisible();

  await ben.goto(chris.url());
  await button(ben, "Approve").click();
  await expect(ben.getByText(/was approved/)).toBeVisible();
  await chris.goto("/library?q=SOT-223");
  await expect(row(chris, "SOT-223")).toContainText(description);
});

test("a file with the name of another footprint needs a decision", async ({ as }) => {
  const ada = await as("ada");
  await newResistor(ada);
  const [, model] = await files(ada, "R_0603");
  const [other] = await files(ada, "C_0603");
  const footprint = file("R_0603.kicad_mod", String(other?.buffer).replaceAll("C_0603", "R_0603"));
  const cad = section(ada, "CAD data");
  const chosen = [...(await files(ada, "R")), footprint, ...(model ? [model] : [])];
  await choose(ada, "Upload files", chosen);
  const window = ada.getByRole("dialog", { name: /^The library has something else/ });
  await expect(window).toContainText(/another footprint R_0603\. \d+ parts use it\./);
  await button(ada, "Keep what the library has").click();
  await expect(window).toHaveCount(0);
  await expect(cad.getByRole("link", { name: "R_0603", exact: true })).toBeVisible();
  await expect(cad.getByText("The library has")).toHaveCount(0);
});

test("a 3D view can be turned with the keyboard", async ({ as }) => {
  const dana = await as("dana");
  await dana.goto("/library?q=SOIC-16W");
  await dana.getByRole("link", { name: "SOIC-16W" }).click();
  await expect(dana.getByRole("link", { name: /^Download/ })).toHaveCount(0); // she only looks
  await button(dana, "Enlarge the 3D view of SOIC-16W").click();
  const view = dana.getByRole("application", { name: /^3D view of SOIC-16W/ });
  await expect(view.locator("canvas")).toBeVisible();
  await expect(view.getByText("Loading")).toHaveCount(0);
  await view.focus();
  const before = await view.screenshot();
  await dana.keyboard.press("ArrowLeft");
  await dana.keyboard.press("ArrowLeft");
  await expect.poll(async () => before.equals(await view.screenshot())).toBe(false);
});

test("a pin and its pad are marked together", async ({ as }) => {
  const dana = await as("dana");
  await dana.goto("/parts/2101-001");
  const cad = section(dana, "CAD data");
  const small = button(dana, "Drawing of SOIC-16W, enlarge");
  const { width, height } = (await small.boundingBox()) ?? { width: 0, height: 0 };
  // The places of the pads are only loaded when somebody comes close.
  await expect(async () => {
    await small.hover({ position: { x: width * 0.25, y: height * 0.17 } });
    await small.hover({ position: { x: width * 0.25 + 1, y: height * 0.17 } });
    await expect(cad.getByText("1 INA, input")).toBeVisible({ timeout: 500 });
  }).toPass();
  await cad.getByRole("heading").first().hover();
  await expect(cad.getByText("1 INA, input")).toHaveCount(0);

  // The keyboard goes from pin to pin.
  await button(dana, "Drawing of Gate_driver_2ch, enlarge").press("Enter");
  const window = dana.getByRole("dialog", { name: "Gate_driver_2ch and SOIC-16W" });
  const pins = window.getByRole("listbox", { name: "Pins of Gate_driver_2ch" });
  const pads = window.getByRole("listbox", { name: "Pads of SOIC-16W" });
  const chosen = (list: typeof pins) => list.getByRole("option", { selected: true });
  await expect(pins).toBeFocused();
  await expect(chosen(pins)).toHaveCount(0);
  for (const [key, pin, pad] of [
    ["ArrowDown", "1 INA, input", "1"],
    ["ArrowRight", "2 INB, input", "2"],
    ["End", /^16 VDDA/, "16"],
    ["ArrowUp", /^15 OUTA/, "15"],
  ] as const) {
    await dana.keyboard.press(key);
    await expect(chosen(pins)).toHaveAccessibleName(pin);
    await expect(chosen(pads)).toHaveAccessibleName(pad);
  }
  await dana.keyboard.type("disab");
  await expect(chosen(pads)).toHaveAccessibleName("5");

  // A click keeps the mark, and a click beside everything takes it away.
  await pads.getByRole("option", { name: "10", exact: true }).click();
  await dana.mouse.move(0, 0);
  await expect(chosen(pins)).toHaveAccessibleName(/^10 OUTB/);
  await pads.click({ position: { x: 2, y: 2 } });
  await expect(chosen(pins)).toHaveCount(0);
  await pads.getByRole("option", { name: "12", exact: true }).click();
  await expect(window.getByText("12 NC, no connect, hidden")).toBeVisible();
  await dana.keyboard.press("Escape");
  await expect(window).toHaveCount(0);
});

test("the check against the convention of KiCad shows where something is wrong", async ({ as }) => {
  const ben = await as("ben");
  await ben.goto("/reviews");
  await ben.getByRole("link", { name: /Longer pads/ }).click();
  const finding = ben.getByRole("listitem").filter({ hasText: /^F5\.3 / });
  await expect(finding).toHaveText(/Pads 1, 2, 3, 4, 5, 6 and 2 more reach beyond the courtyard/);
  // Whoever points at it sees the pads, now and before. So does whoever comes with the keyboard.
  const marked = ben.getByText("1, 2, 3, 4, 5, 6 and 2 more", { exact: true });
  await expect(marked).toHaveCount(0);
  await expect(async () => {
    await heading(ben, /./).hover();
    await finding.hover();
    await expect(marked).toHaveCount(2, { timeout: 500 });
  }).toPass();
  await heading(ben, /./).hover();
  await expect(marked).toHaveCount(0);
  await finding.getByRole("link", { name: "F5.3" }).focus();
  await expect(marked).toHaveCount(2);

  // What follows the convention says so, on the page of the symbol.
  await ben.goto("/library");
  await ben.getByRole("link", { name: "CAN_transceiver" }).click();
  await expect(section(ben, "KiCad Library Convention")).toContainText("Nothing to correct");
});
