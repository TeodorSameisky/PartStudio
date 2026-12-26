import { createHash, randomBytes } from "node:crypto";
import { readFile } from "node:fs/promises";
import type { Page } from "@playwright/test";
import {
  button,
  drawing,
  everybodyCanUse,
  expect,
  heading,
  row,
  test,
  unique,
  waitingProgram,
} from "./test";

test("a portrait is cut with the keyboard and removed again", async ({ as }) => {
  const dana = await as("dana");
  await dana.goto("/account");
  await button(dana, "Change your picture").click();
  const dialog = dana.getByRole("dialog");
  await dialog.getByLabel("New picture").setInputFiles(await drawing(dana, 800, 500));
  const stage = dialog.getByRole("group", { name: /Position of the picture/ });
  const picture = stage.locator("img");
  await expect(picture).toBeVisible();
  const place = () => picture.evaluate((image) => image.getAttribute("style"));
  const before = await place();
  await stage.focus();
  await dana.keyboard.press("ArrowLeft");
  await dana.keyboard.press("ArrowLeft");
  expect(await place()).not.toBe(before);
  await dialog.getByLabel("Zoom").fill("2");
  await button(dana, "Save").click();
  await expect(dialog).toHaveCount(0);
  const own = dana.getByRole("link", { name: "Dana Weiss" }).locator("img");
  await expect(own).toBeVisible();
  const width = () => own.evaluate((image: HTMLImageElement) => image.naturalWidth);
  await expect.poll(width).toBeGreaterThan(0); // it is loaded a moment later

  await button(dana, "Change your picture").click();
  await button(dana, "Remove picture").click();
  const question = dana.getByRole("dialog", { name: "Remove your picture?" });
  await question.getByRole("button", { name: "Remove" }).click();
  await expect(own).toHaveCount(0);
});

/**
 * What an AI client does before anything else: it finds the addresses, registers itself and sends
 * the person to the page where they choose what it may do. Returns its key.
 */
async function connect(page: Page, name: string, choose: () => Promise<void>): Promise<string> {
  const program = await waitingProgram("/callback", "Connected");
  const target = program.address;
  const server = await (await page.request.get("/.well-known/oauth-authorization-server")).json();
  const registered = await page.request.post(server.registration_endpoint, {
    data: { client_name: name, redirect_uris: [target], token_endpoint_auth_method: "none" },
  });
  expect(registered.status()).toBe(201);
  const { client_id } = await registered.json();
  const secret = randomBytes(32).toString("base64url");
  const query = new URLSearchParams({
    response_type: "code",
    client_id,
    redirect_uri: target,
    state: "42",
    scope: server.scopes_supported.join(" "),
    code_challenge: createHash("sha256").update(secret).digest("base64url"),
    code_challenge_method: "S256",
  });
  await page.goto(`${server.authorization_endpoint}?${query}`);
  await expect(heading(page, `Connect ${name}?`)).toBeVisible();
  await choose();
  await button(page, "Connect").click();
  await expect(page.getByText("Connected")).toBeVisible();
  program.stop();
  const back = new URL(page.url());
  expect(back.searchParams.get("state")).toBe("42");
  const answer = await page.request.post(server.token_endpoint, {
    form: {
      grant_type: "authorization_code",
      code: back.searchParams.get("code") ?? "",
      redirect_uri: target,
      client_id,
      code_verifier: secret,
    },
  });
  expect(answer.status()).toBe(200);
  return (await answer.json()).access_token;
}

test("an AI client is connected, limited and disconnected", async ({ as }) => {
  const ada = await as("ada");
  const name = unique("Assistant");
  await ada.goto("/account/ai-clients");
  await expect(ada.getByText(/\/mcp$/).first()).toBeVisible();

  await connect(ada, name, async () => {
    await expect(ada.getByLabel("Parts and their values")).not.toBeChecked();
    await everybodyCanUse(ada, "Consent page");
    // To prepare something it has to read it too. What was chosen stays.
    await ada.getByLabel("Parts, MPNs, symbols and footprints").uncheck();
    await ada.getByLabel("Parts and their values").check();
    await button(ada, "Connect").click();
    await expect(ada.getByText(/also has to read “Parts, MPNs/)).toBeVisible();
    await expect(ada.getByLabel("Parts and their values")).toBeChecked();
    await ada.getByLabel("Parts and their values").uncheck();
    await ada.getByLabel("Parts, MPNs, symbols and footprints").check();
    await ada.getByLabel("Products, PCBs and BOMs").uncheck();
  });

  await ada.goto("/account/ai-clients");
  await expect(row(ada, name)).toContainText("Read parts");
  await expect(row(ada, name)).not.toContainText("products");
  await button(ada, `Change what ${name} may do`).click();
  await ada.getByRole("dialog").getByLabel("Products, PCBs and BOMs").check();
  await ada.getByRole("dialog").getByLabel("PCB revisions and their BOMs").check();
  await button(ada, "Save").click();
  await expect(row(ada, name)).toContainText("Read parts and products, prepare PCBs");

  const admin = await as("admin");
  await admin.goto("/admin/ai-clients");
  await expect(row(admin, name)).toContainText("Ada Lindqvist");

  await button(ada, `Disconnect ${name}`).click();
  await ada.getByRole("dialog").getByRole("button", { name: "Disconnect" }).click();
  await expect(row(ada, name)).toHaveCount(0);
});

test("an AI client prepares a part, and people send and approve it", async ({ as }) => {
  const ada = await as("ada");
  const name = unique("Assistant");
  const token = await connect(ada, name, async () => {
    await ada.getByLabel("Parts and their values").check();
  });
  const description = unique("Resistor 12k");
  const answer = await ada.request.post("/mcp", {
    headers: { Authorization: `Bearer ${token}` },
    data: {
      jsonrpc: "2.0",
      id: 1,
      method: "tools/call",
      params: {
        name: "create_part",
        arguments: {
          category: "1102",
          organisation: "Example Power",
          description,
          values: { Resistance: "12k", Package: "0603" },
        },
      },
    },
  });
  const made = (await answer.json()).result.structuredContent;

  // The link that the client passes on leads to the page where the person checks and sends it.
  await ada.goto(made.check_and_send);
  await expect(heading(ada, new RegExp(made.part.kpn))).toBeVisible();
  await expect(ada.getByText(`Made by Ada Lindqvist, prepared with ${name}`)).toBeVisible();
  await expect(ada.getByText("12 kΩ")).toBeVisible();
  await button(ada, "Send for approval").click();

  const ben = await as("ben");
  await ben.goto("/reviews");
  await row(ben, made.part.kpn).getByRole("link").first().click();
  await expect(ben.getByText(`prepared with ${name}`)).toBeVisible();
  await button(ben, "Approve").click();
  await expect(ben.getByText(/was approved/)).toBeVisible();

  // Only what the client did itself carries its name.
  const admin = await as("admin");
  await admin.goto(`/admin/audit-log?q=${made.part.kpn}`);
  await expect(admin.getByText(`via ${name}`)).toHaveCount(1);
  await admin.getByLabel("Person").selectOption("Anybody via an AI client");
  await expect(admin.getByRole("listitem").filter({ hasText: made.part.kpn })).toHaveCount(1);
});

test("a computer is connected with KiCad and disconnected", async ({ as, playwright }) => {
  const ada = await as("ada");
  const name = unique("Laptop");
  await ada.goto("/account/kicad");
  await button(ada, "Connect a computer").click();
  await ada.getByLabel("Name of the computer").fill(name);
  await button(ada, "Connect").click();
  const steps = ada.getByRole("dialog", { name: `Set up KiCad on ${name}` });
  const address = await steps.getByText(/repository\.json$/).innerText();
  const downloading = ada.waitForEvent("download");
  await steps.getByRole("link", { name: "Download PartStudio.kicad_httplib" }).click();
  const file = await (await downloading).path();
  const { source } = JSON.parse(await readFile(file, "utf8"));
  await button(ada, "Done").click();
  await expect(row(ada, name)).toContainText("Never");

  // What KiCad does. It has no session, only what the person gave it.
  const kicad = await playwright.request.newContext({ userAgent: "KiCad/11.0.2 (Windows 10)" });
  const asked = { headers: { Authorization: `Token ${source.token}` } };
  const categories = await (await kicad.get(`${source.root_url}/v1/categories.json`, asked)).json();
  expect(categories.length).toBeGreaterThan(0);
  const repository = await (await kicad.get(address)).json();
  const list = await (await kicad.get(repository.packages.url)).json();
  const [version] = list.packages[0].versions;
  const library = await (await kicad.get(version.download_url)).body();
  expect(createHash("sha256").update(library).digest("hex")).toBe(version.download_sha256);

  const admin = await as("admin");
  await admin.goto("/admin/kicad");
  await expect(row(admin, name)).toContainText("KiCad 11.0.2");
  await expect(row(admin, name)).toContainText("Ada Lindqvist");
  await button(admin, `Disconnect ${name} of Ada Lindqvist`).click();
  await admin.getByRole("dialog").getByRole("button", { name: "Disconnect" }).click();
  await expect(admin.getByRole("dialog")).toHaveCount(0);
  await expect(row(admin, name)).toHaveCount(0);
  expect((await kicad.get(address)).status()).toBe(401);
  await kicad.dispose();
});
