import { screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { answer, show } from "@/test/show";
import { ChooseForm } from "./ChooseForm";

const draft = { version: null, content: null, change_reason: null };
const row = (id: string, name: string) => ({
  id,
  name,
  version: id,
  drawing: "1",
  description: "",
});
const none = { items: [], total: 0 };
const form = (close = vi.fn()) =>
  show(<ChooseForm kpn="1102-001" draft={draft} automatic="10 kΩ" close={close} />);

test("a click offers what the library has, before anybody types", async () => {
  answer({ body: { items: [row("7", "R"), row("8", "R_Small")], total: 312 } }, { body: none });
  const user = await form();
  const symbol = screen.getByLabelText<HTMLInputElement>(/^Symbol/);
  await user.click(symbol);
  await screen.findByText("The first 2 of 312. Type to find others.");
  await user.click(screen.getByRole("option", { name: "R_Small" }));
  expect(symbol.value).toBe("R_Small");
  await user.click(screen.getByLabelText(/^Footprint/));
  await screen.findByText("The library has no footprint yet.");
});

test("a complete name is enough, whoever types it", async () => {
  const list = { items: [row("7", "R"), row("8", "R_Small")], total: 2 };
  const saved = { body: { open: null } };
  // Both fields ask before anybody types, and again after something was saved.
  const [first, last] = [
    [{ body: list }, { body: none }],
    [{ body: list }, { body: none }],
  ];
  const requests = answer(...first, { body: list }, { body: list }, saved, ...last);
  const close = vi.fn();
  const user = await form(close);
  await user.type(screen.getByLabelText(/^Symbol/), "r{Enter}");
  await waitFor(() => expect(close).toHaveBeenCalled());
  const sent = requests.find(({ method }) => method === "PUT");
  expect(await sent?.json()).toMatchObject({ symbol: "7", footprint: null });
});

test("a name that is not there is refused at its field", async () => {
  const list = { items: [row("8", "R_Small")], total: 1 };
  answer({ body: list }, { body: none }, { body: list }, { body: list });
  const user = await form();
  await user.type(screen.getByLabelText(/^Symbol/), "R{Enter}");
  const text = "The library has no symbol R.";
  await screen.findByRole("combobox", { name: /^Symbol/, description: text });
});
