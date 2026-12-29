import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { fileURLToPath } from "node:url";
import AxeBuilder from "@axe-core/playwright";
import {
  type BrowserContext,
  test as base,
  expect,
  type Locator,
  type Page,
} from "@playwright/test";

export { expect } from "@playwright/test";

/**
 * The people of the example library: ada prepares, ben approves, chris also enters parts that
 * already have a number, dana only looks and admin is the emergency administrator.
 */
export const people = ["admin", "ada", "ben", "chris", "dana"] as const;
export type PersonName = (typeof people)[number];
export const PASSWORD = "only-for-the-end-to-end-tests"; // backend/tests/e2e.py knows it too

/** Where the setup keeps the cookies of a person who signed in. */
export function cookiesOf(person: PersonName): string {
  return fileURLToPath(new URL(`../test-results/.people/${person}.json`, import.meta.url));
}

/** The people of the library use the form of the emergency administrator, closed at first. */
export async function signIn(page: Page, person: PersonName | "backup", password = PASSWORD) {
  const username = page.getByLabel("Username");
  if (!(await username.isVisible())) await page.getByText("Emergency administrator").click();
  await username.fill(person);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

/** Collects what the browser complains about, for example a script the page may not run. */
export function complaints(page: Page): string[] {
  const found: string[] = [];
  page.on("pageerror", (error) => found.push(String(error)));
  page.on("console", (message) => {
    // The browser also reports every request that the server refuses, which tests do on purpose.
    const refused = message.text().startsWith("Failed to load resource");
    if (message.type() === "error" && !refused) found.push(message.text());
  });
  return found;
}

interface Fixtures {
  /** A window in which this person is signed in. */
  as: (person: PersonName) => Promise<Page>;
}

export const test = base.extend<Fixtures>({
  as: async ({ browser }, use) => {
    const contexts: BrowserContext[] = [];
    const errors: string[][] = [];
    await use(async (person) => {
      const context = await browser.newContext({ storageState: cookiesOf(person) });
      contexts.push(context);
      const page = await context.newPage();
      errors.push(complaints(page));
      return page;
    });
    for (const context of contexts) await context.close();
    expect(errors.flat()).toEqual([]);
  },
});

/** The page is not wider than the window. */
export async function fits(page: Page, note: string) {
  const wider = await page.evaluate(() => {
    const { scrollWidth, clientWidth } = document.documentElement;
    return scrollWidth - clientWidth;
  });
  expect.soft(wider, `${note}: wider than the window`).toBeLessThanOrEqual(0);
}

/** What the checks of axe find, for example text that is hard to read or a missing name. */
export async function accessible(axe: AxeBuilder, note: string) {
  const { violations } = await axe.analyze();
  const found = violations.flatMap(({ id, nodes }) =>
    nodes.map(({ target, failureSummary }) => `${id}: ${target.join(" ")} ${failureSummary}`),
  );
  expect.soft(found, note).toEqual([]);
}

/** One of the few pages outside the app, wide and narrow, light and dark. */
export async function everybodyCanUse(page: Page, note: string) {
  const before = page.viewportSize();
  for (const colorScheme of ["dark", "light"] as const) {
    await page.emulateMedia({ colorScheme });
    await accessible(new AxeBuilder({ page }), `${note}, ${colorScheme}`);
  }
  await page.setViewportSize({ width: 360, height: 740 });
  await fits(page, note);
  if (before) await page.setViewportSize(before);
}

/** The database is the same for all tests, so everything they make gets a name of its own. */
export function unique(name: string): string {
  return `${name} ${Math.random().toString(36).slice(2, 8)}`;
}

export function heading(page: Page, name: string | RegExp) {
  return page.getByRole("heading", { level: 1, name, exact: true });
}

/** The row of a table that contains this text. */
export function row(page: Page, text: string | RegExp) {
  return page.getByRole("row").filter({ hasText: text });
}

/** The open window. A notice is a dialog too and stays for some seconds, but it has no name. */
export function openWindow(page: Page) {
  return page.getByRole("dialog", { name: /./ });
}

export function button(page: Page, name: string) {
  return page.getByRole("button", { name, exact: true });
}

/** A picture of this size, drawn by the browser. */
export async function drawing(page: Page, width: number, height: number) {
  const address = await page.evaluate(
    ([width, height]) => {
      const canvas = document.createElement("canvas");
      Object.assign(canvas, { width, height });
      const pen = canvas.getContext("2d");
      if (!pen) return "";
      pen.fillStyle = "steelblue";
      pen.fillRect(0, 0, width, height);
      pen.fillStyle = "white";
      pen.fillRect(width / 4, height / 4, width / 2, height / 2);
      return canvas.toDataURL("image/png");
    },
    [width, height] as const,
  );
  const buffer = Buffer.from(address.split(",")[1] ?? "", "base64");
  return { name: "drawing.png", mimeType: "image/png", buffer };
}

/** Pastes a picture as the browser does after somebody made a screenshot. */
export async function pasteDrawing(field: Locator, width: number, height: number) {
  const { name, mimeType, buffer } = await drawing(field.page(), width, height);
  await field.focus();
  await field.evaluate(
    (element, { name, mimeType, content }) => {
      const bytes = Uint8Array.from(atob(content), (letter) => letter.charCodeAt(0));
      const clipboardData = new DataTransfer();
      clipboardData.items.add(new File([bytes], name, { type: mimeType }));
      element.dispatchEvent(
        new ClipboardEvent("paste", { clipboardData, bubbles: true, cancelable: true }),
      );
    },
    { name, mimeType, content: buffer.toString("base64") },
  );
}

/**
 * A program on this computer, such as KiCad or Claude Code. It waits until the browser comes back
 * from the page where a person agreed. Playwright cannot play it, because it leaves redirects alone.
 */
export async function waitingProgram(path: string, answer: string) {
  const server = createServer((_request, response) => response.end(answer));
  await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
  const { port } = server.address() as AddressInfo;
  return { address: `http://127.0.0.1:${port}${path}`, stop: () => server.close() };
}

export function csv(name: string, ...lines: string[]) {
  return { name, mimeType: "text/csv", buffer: Buffer.from(`${lines.join("\n")}\n`) };
}
