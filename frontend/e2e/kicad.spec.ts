import AxeBuilder from "@axe-core/playwright";
import { Kicad } from "./kicad";
import { accessible, button, everybodyCanUse, expect, fits, heading, test } from "./test";

test("a part is found in the panel, looked at and placed", async ({ as, browser }) => {
  const ben = await as("ben");
  const kicad = await Kicad.start(browser);
  const { page } = kicad;
  await expect(heading(page, "PartStudio")).toBeVisible();
  await everybodyCanUse(page, "The panel, signed out");
  await button(page, "Sign in").click();
  await kicad.answers(await kicad.hears("REMOTE_LOGIN"), { authenticated: false, started: true });
  await expect(page.getByText("Go on in your browser.")).toBeVisible();

  await kicad.signIn(ben);
  await expect(page.getByRole("listitem").first()).toBeVisible();
  await page.getByRole("searchbox").fill("gate driver");
  await expect(page.getByRole("listitem")).toHaveCount(1);
  await page.getByRole("group").click();
  const symbol = page.getByRole("img", { name: /^Drawing of/ }).first();
  await expect(symbol).toBeVisible();
  for (const colorScheme of ["dark", "light"] as const) {
    await page.emulateMedia({ colorScheme });
    await accessible(new AxeBuilder({ page }), `The panel, ${colorScheme}`);
  }
  await fits(page, "The panel");

  await button(page, "Place 2101-001 in the schematic").click();
  const message = await kicad.hears("PLACE_COMPONENT");
  await kicad.answers(message);
  expect(message.parameters).toEqual({ library: "partstudio" });
  const text = (data: string) => Buffer.from(data, "base64").toString();
  const files: { type: string; name: string; content: string }[] = JSON.parse(text(message.data));
  const placed = files.find((file) => file.type === "symbol");
  expect(placed?.name).toBe("2101-001");
  expect(text(placed?.content ?? "")).toContain('(symbol "2101-001"');
  expect(files.some((file) => file.type === "footprint")).toBe(true);
  expect(kicad.errors).toEqual([]);
  await page.context().close();
});

test("whoever is disconnected in PartStudio has to sign in again", async ({ as, browser }) => {
  const chris = await as("chris");
  const kicad = await Kicad.start(browser);
  const { page } = kicad;
  await kicad.signIn(chris);
  await expect(page.getByRole("listitem").first()).toBeVisible();

  await chris.goto("/account/kicad");
  await button(chris, "Disconnect the panel").click();
  await chris.getByRole("dialog").getByRole("button", { name: "Disconnect" }).click();
  await expect(chris.getByText("Not connected.")).toBeVisible();

  await page.getByRole("searchbox").fill("regulator");
  await button(page, "Sign in").click();
  // KiCad does not know it yet and believes that its token still counts.
  await kicad.answers(await kicad.hears("REMOTE_LOGIN"), { authenticated: true });
  const { parameters } = await kicad.hears("REMOTE_LOGIN");
  expect(parameters).toEqual({ sign_out: true });
  await kicad.signOut();
  expect((await kicad.hears("REMOTE_LOGIN")).parameters).toEqual({ interactive: true });
  await page.context().close();
});

test("whoever signs out in KiCad no longer sees the parts", async ({ as, browser }) => {
  const kicad = await Kicad.start(browser);
  const { page } = kicad;
  await kicad.signIn(await as("ben"));
  await expect(page.getByRole("listitem").first()).toBeVisible();
  await kicad.load();
  await expect(page.getByRole("listitem").first()).toBeVisible();
  await kicad.signOut();
  await expect(page.getByText("Sign in to see the parts.")).toBeVisible();
  await page.context().close();
});

test("administrators see who uses the panel", async ({ as, browser }) => {
  const ada = await as("ada");
  const kicad = await Kicad.start(browser);
  await kicad.signIn(ada);
  await expect(kicad.page.getByRole("listitem").first()).toBeVisible();
  const admin = await as("admin");
  await admin.goto("/admin/kicad");
  const panels = admin.getByRole("table", { name: "Remote Symbols panel" });
  await expect(panels).toContainText("Ada Lindqvist");
  await button(admin, "Disconnect the panel of Ada Lindqvist").click();
  await admin.getByRole("dialog").getByRole("button", { name: "Disconnect" }).click();
  await expect(panels).not.toContainText("Ada Lindqvist");
  await kicad.page.context().close();
});
