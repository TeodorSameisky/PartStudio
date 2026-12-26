import { screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { ItemVersionInfo } from "@/api";
import { answer, show } from "@/test/show";
import { Convention } from "./Convention";
import { DrawingGroup } from "./Drawing";

const item = (id: string) =>
  ({ id, name: "SO-8", kind: "footprint", drawing: id }) as ItemVersionInfo;
const finding = (rule: string, text: string, must = true) => ({
  ...{ rule, text, must, numbers: [] },
  link: `https://klc.kicad.org/footprint/${rule}/`,
});
const convention = (id: string) =>
  show(
    <DrawingGroup items={[item(id)]}>
      <Convention item={item(id)} />
    </DrawingGroup>,
  );

test("nothing to correct is one line", async () => {
  answer({ body: [] });
  await convention("one");
  await screen.findByText("Follows the KiCad Library Convention");
  expect(screen.queryByRole("list")).toBeNull();
});

test("rules come before recommendations, each with a link to its text", async () => {
  answer({
    body: [finding("F9.1", "There are no keywords.", false), finding("F5.3", "Too small.")],
  });
  await convention("two");
  const lists = await screen.findAllByRole("list");
  expect(lists.map((list) => list.textContent)).toEqual([
    "F5.3 Too small.",
    "F9.1 There are no keywords.",
  ]);
  const link = screen.getByRole<HTMLAnchorElement>("link", { name: "F5.3" });
  expect(link.href).toBe("https://klc.kicad.org/footprint/F5.3/");
  screen.getByText("KiCad Library Convention");
  screen.getByText("Recommendations");
});

test("only the first of many are shown at once", async () => {
  answer({ body: Array.from({ length: 9 }, (_, index) => finding(`F${index}`, "Wrong.")) });
  await convention("three");
  const more = (await screen.findByText("4 more")).closest("details") as HTMLDetailsElement;
  expect(within(more).getAllByRole("listitem", { hidden: true })).toHaveLength(4);
  expect(more.open).toBe(false);
});
