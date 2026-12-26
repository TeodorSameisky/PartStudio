import { complaints, everybodyCanUse, expect, heading, signIn, test } from "./test";

test("whoever opens a page signs in first and then comes to that page", async ({ page }) => {
  await page.goto("/parts?q=10k&status=approved");
  await expect(page).toHaveURL(/\/accounts\/login\/\?next=/);
  await everybodyCanUse(page, "Sign-in");
  await signIn(page, "dana", "wrong");
  await expect(page.getByText(/not correct/)).toBeVisible();
  await signIn(page, "dana");
  await expect(heading(page, "Parts")).toBeVisible();
  await expect(page).toHaveURL(/\/parts\?q=10k&status=approved$/);
});

// Only a browser notices if a rule of the page keeps the form from leading on to the provider.
test("the sign-in of the company leads to the page that somebody wanted", async ({ page }) => {
  const errors = complaints(page);
  await page.goto("/account");
  await page.getByRole("button", { name: "Continue with Authentik" }).click();
  await expect(page).toHaveURL("/account");
  await expect(page.getByRole("main").getByText("Erin Example")).toBeVisible();
  await expect(page.getByText("Ask an administrator to give you a role")).toBeVisible();
  expect(errors).toEqual([]);
});

test("signing out ends the session", async ({ page }) => {
  await page.goto("/accounts/login/");
  await signIn(page, "dana");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/accounts\/login\//);
  expect((await page.request.get("/api/v1/session")).status()).toBe(401);
});

test("a session that ended during the work leads to the sign-in and back", async ({ as }) => {
  const dana = await as("dana");
  await dana.goto("/products");
  await expect(heading(dana, "Products")).toBeVisible();
  await dana.context().clearCookies();
  await dana.getByRole("link", { name: "PCBs" }).click();
  await expect(dana).toHaveURL(/\/accounts\/login\/\?next=%2Fpcbs/);
});

test("people see only what they may do", async ({ as }) => {
  const dana = await as("dana");
  await dana.goto("/parts/1102-001");
  await expect(heading(dana, "1102-001")).toBeVisible();
  await expect(dana.getByRole("link", { name: "Edit" })).toHaveCount(0);
  await expect(dana.getByRole("heading", { name: "Offers" })).toHaveCount(0);
  await expect(dana.getByRole("link", { name: "Administration" })).toHaveCount(0);
  await dana.goto("/admin/people");
  await expect(heading(dana, "Not allowed")).toBeVisible();
});

test("an address that does not exist says so", async ({ as }) => {
  const dana = await as("dana");
  await dana.goto("/nothing/here");
  await expect(heading(dana, /not found/i)).toBeVisible();
  await dana.goto("/parts/1102-999");
  await expect(dana.getByText(/does not exist/)).toBeVisible();
});
