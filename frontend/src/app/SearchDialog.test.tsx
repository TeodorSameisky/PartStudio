import { act, screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { show } from "@/test/show";
import { SearchDialog } from "./SearchDialog";

/** Opens the search. Every answer waits until the test gives it. */
async function search() {
  const waiting = new Map<string | null, (answer: Response) => void>();
  vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
    const { searchParams } = new URL((input as Request).url);
    return new Promise((resolve) => waiting.set(searchParams.get("q"), resolve));
  });
  const user = await show(
    <main>
      <SearchDialog open onClose={() => {}} />
    </main>,
  );
  const field = screen.getByRole("combobox");
  const asked = (q: string) => waitFor(() => expect([...waiting.keys()]).toContain(q));
  const found = async (q: string, ...kpns: string[]) => {
    await asked(q);
    const items = kpns.map((kpn) => ({ key: kpn, name: kpn, about: "", link: `/parts/${kpn}` }));
    const areas = [{ area: "parts", total: items.length, items }];
    return act(async () => waiting.get(q)?.(Response.json({ areas, only: null })));
  };
  return { type: (text: string) => user.type(field, text), waiting, asked, found };
}

const stays = () => expect(screen.queryByText("Another page")).toBeNull();

test("enter waits for the answer to what was typed", async () => {
  const { type, found } = await search();
  await type("1102-00");
  await found("1102-00", "1102-001", "1102-002");
  await type("8{Enter}");
  stays();
  await found("1102-008", "1102-008", "1102-0081");
  await screen.findByText("/parts/1102-008");
});

test("a scanner is faster than every answer", async () => {
  const { type, found } = await search();
  await type("1102-008{Enter}");
  await found("1102-008", "1102-008");
  await screen.findByText("/parts/1102-008");
});

test("not every letter is a request", async () => {
  const { type, waiting, asked } = await search();
  await type("isolated gate driver");
  await asked("isolated gate driver");
  expect(waiting.size).toBeLessThan(10);
});

test("who types on after enter does not want to leave yet", async () => {
  const { type, asked, found } = await search();
  await type("1102-00{Enter}");
  await asked("1102-00");
  await type("8");
  await found("1102-00", "1102-001");
  await found("1102-008", "1102-008");
  stays();
  await type("{Enter}");
  await screen.findByText("/parts/1102-008");
});

test("a hit that somebody marked is opened, whatever is still on its way", async () => {
  const { type, found } = await search();
  await type("1102-00");
  await found("1102-00", "1102-001", "1102-002");
  await type("8{ArrowDown}{Enter}");
  await screen.findByText("/parts/1102-002");
});

test("enter leads nowhere if nothing is found", async () => {
  const { type, found } = await search();
  await type("9999{Enter}");
  await found("9999");
  await screen.findByText("Nothing found for “9999”.");
  stays();
});
