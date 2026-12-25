/** The emergency administrator with a security key. The browser imitates the key itself. */
import type { Page } from "@playwright/test";
import {
  button,
  complaints,
  everybodyCanUse,
  expect,
  heading,
  PASSWORD,
  row,
  signIn,
  test,
} from "./test";

/** Plugs in a key that somebody touches at once. Only this page sees it. */
async function plugIn(page: Page) {
  const browser = await page.context().newCDPSession(page);
  await browser.send("WebAuthn.enable");
  await browser.send("WebAuthn.addVirtualAuthenticator", {
    options: { protocol: "ctap2", transport: "usb", automaticPresenceSimulation: true },
  });
}

async function press(page: Page, name: string) {
  await page.getByRole("dialog").getByRole("button", { name, exact: true }).click();
}

test("with a security key the password alone is not enough", async ({ page, browser }) => {
  const stranger = await (await browser.newContext()).newPage();
  const errors = [complaints(page), complaints(stranger)];
  const dialog = page.getByRole("dialog");
  await plugIn(page);
  await page.goto("/account");
  await signIn(page, "backup");
  await expect(page.getByText("Your password alone is enough to sign in.")).toBeVisible();

  await button(page, "Add a security key").click();
  await dialog.getByLabel("Name").fill("On my key ring");
  await dialog.getByLabel("Your password").fill("wrong");
  await press(page, "Add");
  await expect(dialog.getByText("This password is not correct.")).toBeVisible();
  await dialog.getByLabel("Your password").fill(PASSWORD);
  await press(page, "Add");
  await expect(row(page, "On my key ring")).toContainText("Never");

  await button(page, "Add a security key").click();
  await dialog.getByLabel("Name").fill("The same again");
  await dialog.getByLabel("Your password").fill(PASSWORD);
  await press(page, "Add");
  await expect(dialog.getByText("This key is already registered.")).toBeVisible();
  await press(page, "Cancel");

  // Somebody who knows the password but has another key.
  await plugIn(stranger);
  await stranger.goto("/parts");
  await signIn(stranger, "backup");
  await expect(heading(stranger, "Security key")).toBeVisible();
  const problem = stranger.getByRole("alert");
  await expect(problem).toHaveText("The key was not used. Please try again.");
  await expect(button(stranger, "Try again")).toBeFocused();
  await everybodyCanUse(stranger, "Security key");
  await button(stranger, "Try again").click();
  await expect(problem).toHaveText("The key was not used. Please try again.");
  expect((await stranger.request.get("/api/v1/session")).status()).toBe(401);
  await button(stranger, "Cancel").click();
  await expect(heading(stranger, "PartStudio")).toBeVisible();

  // Password and key together lead to the page that was asked for.
  await button(page, "Sign out").click();
  await page.goto("/parts?q=10k");
  await signIn(page, "backup");
  await expect(heading(page, "Parts")).toBeVisible();
  await expect(page).toHaveURL(/\/parts\?q=10k$/);

  await page.goto("/account");
  await expect(row(page, "On my key ring")).not.toContainText("Never");
  await button(page, "Remove On my key ring").click();
  await dialog.getByLabel("Your password").fill(PASSWORD);
  await press(page, "Remove");
  await expect(page.getByText("Your password alone is enough to sign in.")).toBeVisible();
  await stranger.goto("/account");
  await signIn(stranger, "backup");
  await expect(heading(stranger, "Account")).toBeVisible();

  expect(errors.flat()).toEqual([]);
  await stranger.context().close();
});
