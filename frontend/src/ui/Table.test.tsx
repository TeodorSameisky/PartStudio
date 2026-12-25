import { screen, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { show } from "@/test/show";
import { Pager } from "./Pager";
import { type Column, Table } from "./Table";

interface Part {
  kpn: string;
  pieces: number;
}

// The key of a column can be an ID, which has minus signs of its own.
const PIECES = "7b2b4ac7-bdbe-4520";

const columns: Column<Part>[] = [
  { key: "kpn", header: "Part number", main: true, sortable: true, cell: (part) => part.kpn },
  { key: PIECES, header: "Pieces", numeric: true, sortable: true, cell: (part) => part.pieces },
];
const rows = [
  { kpn: "1102-001", pieces: 3 },
  { kpn: "1102-002", pieces: 5 },
];

test("every row is named by its main column", async () => {
  await show(<Table label="Parts" columns={columns} rows={rows} rowKey={(part) => part.kpn} />);
  const table = screen.getByRole("table", { name: "Parts" });
  const row = within(table).getByRole("row", { name: /1102-002/ });
  expect(within(row).getByRole("rowheader").textContent).toBe("1102-002");
  expect(within(row).getByRole("cell").textContent).toBe("5");
});

test("an empty table says so instead of showing only its header", async () => {
  await show(
    <Table label="Parts" columns={columns} rows={[]} rowKey={String} empty="No part fits." />,
  );
  expect(screen.queryByRole("table")).toBeNull();
  expect(screen.getByText("No part fits.")).toBeDefined();
});

test("the header sorts, and a second click turns the order round", async () => {
  const onSort = vi.fn();
  const table = (sort: string) => (
    <Table
      label="Parts"
      columns={columns}
      rows={rows}
      rowKey={(part) => part.kpn}
      sort={sort}
      onSort={onSort}
    />
  );
  const user = await show(table(PIECES));
  const header = screen.getByRole("columnheader", { name: "Pieces" });
  expect(header.getAttribute("aria-sort")).toBe("ascending");
  await user.click(screen.getByRole("button", { name: "Pieces" }));
  await user.click(screen.getByRole("button", { name: "Part number" }));
  expect(onSort.mock.calls).toEqual([[`-${PIECES}`], ["kpn"]]);
});

test("sorted downwards, a click goes back to the usual order", async () => {
  const onSort = vi.fn();
  const user = await show(
    <Table
      label="Parts"
      columns={columns}
      rows={rows}
      rowKey={(part) => part.kpn}
      sort={`-${PIECES}`}
      onSort={onSort}
    />,
  );
  const header = screen.getByRole("columnheader", { name: "Pieces" });
  expect(header.getAttribute("aria-sort")).toBe("descending");
  await user.click(screen.getByRole("button", { name: "Pieces" }));
  expect(onSort).toHaveBeenCalledExactlyOnceWith(PIECES);
});

test("pages say where somebody is and end at both ends", async () => {
  const onPage = vi.fn();
  const user = await show(<Pager page={3} pageSize={100} total={250} one="part" onPage={onPage} />);
  expect(screen.getByText("201 to 250 of 250 parts")).toBeDefined();
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Next page" }).disabled).toBe(true);
  await user.click(screen.getByRole("button", { name: "Previous page" }));
  expect(onPage).toHaveBeenCalledExactlyOnceWith(2);
});

test("a single page has nothing to turn", async () => {
  await show(<Pager page={1} pageSize={100} total={1} one="part" onPage={() => {}} />);
  expect(screen.getByText("1 part")).toBeDefined();
  expect(screen.queryByRole("button")).toBeNull();
});
