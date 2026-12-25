import { screen } from "@testing-library/react";
import { expect, test } from "vitest";
import type { BomPlace } from "@/api";
import { show } from "@/test/show";
import { BomPart, lineKey, MpnName, ProductLink } from "./Names";

const place: BomPlace = {
  pcb: "Gate driver",
  revision: { id: "r1", name: "B", state: "approved" },
  references: "R17, R18",
};

test("a known part of a BOM leads to its page", async () => {
  await show(
    <BomPart
      line={{ kpn: "1102-001", known: true, description: "Resistor 10k", places: [place] }}
    />,
  );
  expect(screen.getByRole("link", { name: "1102-001" }).getAttribute("href")).toBe(
    "/parts/1102-001",
  );
  expect(screen.queryByText(/Gate driver/)).toBeNull();
});

test("a line without a number says where it is", async () => {
  await show(<BomPart line={{ kpn: "", known: false, description: "", places: [place] }} />);
  expect(screen.getByText("No number")).toBeDefined();
  expect(screen.getByText("Gate driver B: R17, R18")).toBeDefined();
  expect(screen.queryByRole("link")).toBeNull();
});

test("lines without a number can be told apart", () => {
  const other = { ...place, references: "TP1" };
  expect(lineKey({ kpn: "1102-001", places: [place] })).toBe("1102-001");
  expect(lineKey({ kpn: "", places: [place] })).not.toBe(lineKey({ kpn: "", places: [other] }));
});

test("only products that are not active say what they are", async () => {
  await show(
    <>
      <ProductLink product={{ id: "p1", name: "Drive", lifecycle: "active" }} />
      <ProductLink product={{ id: "p2", name: "Bench", lifecycle: "discontinued" }} />
    </>,
  );
  expect(document.body.textContent).toContain("DriveBench (discontinued)");
});

test("an MPN shows its datasheet and what is special about it", async () => {
  await show(
    <MpnName
      restriction="Only for 24 V"
      mpn={{
        id: "m1",
        mpn: "RC0603",
        manufacturer: "Yageo",
        description: "",
        datasheet_url: "https://example.com/rc.pdf",
        state: "approved",
        status: "active",
        last_buy_date: null,
        rohs: "compliant",
        custom_made: true,
      }}
    />,
  );
  expect(screen.getByRole("link", { name: "Datasheet of RC0603" }).getAttribute("href")).toBe(
    "https://example.com/rc.pdf",
  );
  expect(screen.getByText("Made to our specification")).toBeDefined();
  expect(screen.getByText("Only for 24 V")).toBeDefined();
});
