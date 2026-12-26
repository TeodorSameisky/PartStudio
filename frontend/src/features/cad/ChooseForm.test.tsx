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
const form = (close = vi.fn()) =>
  show(<ChooseForm kpn="1102-001" draft={draft} automatic="10 kΩ" close={close} />);

test("a complete name is enough, whoever types it", async () => {
  const list = { items: [row("7", "R"), row("8", "R_Small")], total: 2 };
  const saved = { body: { open: null } };
  const requests = answer({ body: list }, { body: list }, saved, { body: list });
  const close = vi.fn();
  const user = await form(close);
  await user.type(screen.getByLabelText(/^Symbol/), "r{Enter}");
  await waitFor(() => expect(close).toHaveBeenCalled());
  const sent = requests.find(({ method }) => method === "PUT");
  expect(await sent?.json()).toMatchObject({ symbol: "7", footprint: null });
});

test("a name that is not there is refused at its field", async () => {
  const list = { items: [row("8", "R_Small")], total: 1 };
  answer({ body: list }, { body: list });
  const user = await form();
  await user.type(screen.getByLabelText(/^Symbol/), "R{Enter}");
  const text = "The library has no symbol R.";
  await screen.findByRole("combobox", { name: /^Symbol/, description: text });
});
