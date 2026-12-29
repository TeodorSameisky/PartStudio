import { screen, waitFor, within } from "@testing-library/react";
import { Suspense } from "react";
import { expect, test } from "vitest";
import type { PriceProvider } from "@/api";
import { answer, press, show } from "@/test/show";
import { ProvidersTab } from "./PriceTabs";

const digikey: PriceProvider = {
  code: "digikey",
  name: "DigiKey",
  enabled: true,
  cache_hours: 24,
  quota: 1000,
  counted: "requests",
  period: "day",
  used: 132,
  used_up: false,
  history: [
    { begins: "2026-12-28", used: 1000 },
    { begins: "2026-12-29", used: 132 },
  ],
  has_keys: true,
  keys: ["DIGIKEY_CLIENT_ID"],
  portal: "https://developer.digikey.com/",
  note: "",
};
const octopart: PriceProvider = {
  ...digikey,
  code: "octopart",
  name: "Octopart",
  quota: null,
  counted: "parts",
  period: "month",
  used: 0,
  history: [{ begins: "2026-12-01", used: 0 }],
};

const tab = () =>
  show(
    <Suspense>
      <ProvidersTab />
    </Suspense>,
  );
const row = async (name: string) =>
  within((await screen.findByRole("rowheader", { name })).closest("tr") as HTMLElement);

test("the usage stands beside the quota, or alone without one", async () => {
  answer({ body: [digikey, octopart] });
  await tab();
  const first = await row("DigiKey");
  expect(first.getByRole("cell", { name: /^132 of 1,000 ?requests today$/ })).toBeTruthy();
  expect(first.getByText("In use")).toBeTruthy();
  const second = await row("Octopart");
  expect(second.getByRole("cell", { name: /^0 ?parts this month$/ })).toBeTruthy();
  expect(second.queryByText(/^last/)).toBeNull(); // nothing was used yet
});

test("the status says why a provider is not asked", async () => {
  const states = [
    { ...digikey, code: "1", name: "A", used: 1000, used_up: true },
    { ...digikey, code: "2", name: "B", enabled: false, used_up: true },
    { ...digikey, code: "3", name: "C", has_keys: false, enabled: false },
  ];
  answer({ body: states });
  await tab();
  expect((await row("A")).getByText("Quota used up")).toBeTruthy();
  expect((await row("B")).getByText("Turned off")).toBeTruthy();
  expect((await row("C")).getByText("Access key missing")).toBeTruthy();
});

test("the bars lead to all numbers, the newest first", async () => {
  answer({ body: [digikey] });
  const user = await tab();
  await user.click(
    await screen.findByRole("button", { name: "Usage of DigiKey in the last 2 days" }),
  );
  const window = within(await screen.findByRole("dialog", { name: "Usage of DigiKey" }));
  expect(window.getByText("The quota is 1,000 requests per day.")).toBeTruthy();
  const texts = (role: string) => window.getAllByRole(role).map((one) => one.textContent);
  expect(texts("term")).toEqual(["29 Dec 2026", "28 Dec 2026"]);
  expect(texts("definition")).toEqual(["132", "1,000"]);
});

test("a quota that cannot be read is refused, and an empty one is removed", async () => {
  const wrong = { quota: ["Enter a whole number."] };
  const requests = answer(
    { body: [digikey] },
    { status: 422, body: { title: "Check the fields.", code: "invalid", fields: wrong } },
    { body: digikey },
    { body: [digikey] },
    { body: { ...digikey, quota: null } },
    { body: [{ ...digikey, quota: null }] },
  );
  const sent = (index: number) => requests[index]?.clone().json();
  const user = await tab();
  await user.click(await screen.findByRole("button", { name: "Edit DigiKey" }));
  const quota = () => screen.getByLabelText<HTMLInputElement>(/^Quota of requests per day/);
  expect(quota().value).toBe("1000");

  await user.clear(quota());
  await user.type(quota(), "a lot");
  await press(user, "Save");
  await screen.findByText("Enter a whole number.");
  expect((await sent(1)).quota).toBe(0.5); // not null, which would remove the quota

  await user.clear(quota());
  await user.type(quota(), "1,500");
  await press(user, "Save");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(await sent(2)).toEqual({ enabled: true, cache_hours: 24, quota: 1500 });

  await user.click(screen.getByRole("button", { name: "Edit DigiKey" }));
  await user.clear(quota());
  await press(user, "Save");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect((await sent(4)).quota).toBeNull();
});
