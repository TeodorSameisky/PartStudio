import { createHash, randomBytes } from "node:crypto";
import { button, drawing, expect, heading, row, test, unique } from "./test";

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
  expect(await own.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);

  await button(dana, "Change your picture").click();
  await button(dana, "Remove picture").click();
  const question = dana.getByRole("dialog", { name: "Remove your picture?" });
  await question.getByRole("button", { name: "Remove" }).click();
  await expect(own).toHaveCount(0);
});

test("an AI client is connected, limited and disconnected", async ({ as }) => {
  const ada = await as("ada");
  const name = unique("Assistant");
  const target = "http://127.0.0.1:48123/callback";
  await ada.goto("/account/ai-clients");
  await expect(ada.getByText(/\/mcp$/).first()).toBeVisible();

  // What the client does: it finds the addresses, registers itself and sends the person there.
  const server = await (await ada.request.get("/.well-known/oauth-authorization-server")).json();
  const registered = await ada.request.post(server.registration_endpoint, {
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
  await ada.goto(`${server.authorization_endpoint}?${query}`);
  await expect(heading(ada, `Connect ${name}?`)).toBeVisible();
  await ada.getByLabel(/View products/).uncheck();
  await ada.route(`${target}**`, (route) => route.fulfill({ body: "Connected" }));
  await button(ada, "Connect").click();
  await expect(ada.getByText("Connected")).toBeVisible();
  const back = new URL(ada.url());
  expect(back.searchParams.get("state")).toBe("42");
  const answer = await ada.request.post(server.token_endpoint, {
    form: {
      grant_type: "authorization_code",
      code: back.searchParams.get("code") ?? "",
      redirect_uri: target,
      client_id,
      code_verifier: secret,
    },
  });
  expect(answer.status()).toBe(200);

  await ada.goto("/account/ai-clients");
  await expect(row(ada, name)).toContainText("View parts");
  await expect(row(ada, name)).not.toContainText("View products");
  await button(ada, `Change what ${name} may see`).click();
  await ada
    .getByRole("dialog")
    .getByLabel(/View products/)
    .check();
  await button(ada, "Save").click();
  await expect(row(ada, name)).toContainText("View products");

  const admin = await as("admin");
  await admin.goto("/admin/ai-clients");
  await expect(row(admin, name)).toContainText("Ada Lindqvist");

  await button(ada, `Disconnect ${name}`).click();
  await ada.getByRole("dialog").getByRole("button", { name: "Disconnect" }).click();
  await expect(row(ada, name)).toHaveCount(0);
});
