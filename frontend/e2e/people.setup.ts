import { test as setup } from "@playwright/test";
import { cookiesOf, expect, people, signIn } from "./test";

// One after the other. All at once is too much for a server that has just started.
setup.describe.configure({ mode: "default" });

for (const person of people) {
  setup(`${person} signs in`, async ({ page }) => {
    await page.goto("/accounts/login/");
    await signIn(page, person);
    await expect(page.getByRole("heading", { level: 1, name: "Reviews" })).toBeVisible();
    await page.context().storageState({ path: cookiesOf(person) });
  });
}
