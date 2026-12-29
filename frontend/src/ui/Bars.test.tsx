import { fireEvent, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { show } from "@/test/show";
import { Bars } from "./Bars";

const bars = [
  { key: "1", value: 0, text: "1 Dec: 0 used" },
  { key: "2", value: 1, text: "2 Dec: 1 used" },
  { key: "3", value: 500, text: "3 Dec: 500 used" },
];
const tallest = (picture: Element) =>
  [...picture.querySelectorAll(".bar, [class*=_bar_]")].map((bar) =>
    Number(bar.getAttribute("height")),
  );

test("bars are measured against the limit, and a little is still visible", async () => {
  await show(<Bars label="Usage" bars={bars} limit={1000} />);
  expect(tallest(screen.getByRole("button", { name: "Usage" }))).toEqual([0, 1, 12]);
});

test("more than the limit is still inside of the picture", async () => {
  await show(<Bars label="Usage" bars={bars} limit={100} />);
  expect(Math.max(...tallest(screen.getByRole("button", { name: "Usage" })))).toBe(24);
});

test("whoever points at a bar sees what it stands for", async () => {
  const user = await show(<Bars label="Usage" bars={bars} />);
  await user.tab();
  await screen.findByText("3 Dec: 500 used"); // the present, for whoever comes with the keyboard
  const [first] = screen.getByRole("button", { name: "Usage" }).querySelectorAll("g");
  if (!first) throw new Error("There is no bar.");
  fireEvent.pointerEnter(first);
  await screen.findByText("1 Dec: 0 used");
});
