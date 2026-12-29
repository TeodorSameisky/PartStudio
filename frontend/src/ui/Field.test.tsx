import { Link } from "@tanstack/react-router";
import { act, screen, waitFor } from "@testing-library/react";
import { useEffect, useState } from "react";
import { expect, test, vi } from "vitest";
import { press, show } from "@/test/show";
import { Button } from "./Button";
import { SearchField, SelectField } from "./Field";
import { Form, useForm } from "./Form";
import { Suggest } from "./Suggest";

type Send = (values: { to: string; pcb: string }) => Promise<unknown>;

function Example({ send }: { send: Send }) {
  const form = useForm({ initial: { to: "", pcb: "" }, send });
  return (
    <Form form={form}>
      <SelectField
        {...form.field("to")}
        label="Send to"
        options={[
          ["", "Everyone"],
          ["1", "Ben"],
        ]}
      />
      <SelectField
        {...form.field("pcb")}
        label="PCB"
        prompt="Choose a PCB"
        options={[["7", "Gate driver"]]}
      />
      <Button type="submit">Save</Button>
    </Form>
  );
}

test("a list has to be chosen from only if it asks for it", async () => {
  const send = vi.fn<Send>().mockResolvedValue({});
  const user = await show(<Example send={send} />);
  await press(user, "Save");
  expect(send).not.toHaveBeenCalled();

  await user.selectOptions(screen.getByLabelText("PCB"), "Gate driver");
  expect(screen.queryByRole("option", { name: "Choose a PCB" })).toBeNull();
  await press(user, "Save");
  await waitFor(() => expect(send).toHaveBeenCalledExactlyOnceWith({ to: "", pcb: "7" }, ""));
});

interface MakerProps {
  known?: string;
  /** The answer to what is typed never arrives. */
  late?: boolean;
  onPick?: () => void;
}

function Maker({ known = "", late = false, onPick = () => {} }: MakerProps) {
  const [name, setName] = useState(known);
  const [typed, setTyped] = useState("");
  const found = ["Vishay", "Yageo"].filter((one) => one.includes(typed));
  return (
    <Suggest
      name="maker"
      label="Manufacturer"
      value={name}
      onChange={setName}
      onSearch={setTyped}
      items={late && typed ? undefined : found}
      itemKey={String}
      itemText={String}
      onPick={onPick}
    />
  );
}

const suggested = () => screen.queryAllByRole("option").map((one) => one.textContent);

test("escape keeps the text of a field with suggestions", async () => {
  const user = await show(<Maker />);
  const field = screen.getByLabelText<HTMLInputElement>("Manufacturer");
  await user.type(field, "Vishay{Escape}{Escape}");
  expect(field.value).toBe("Vishay");
});

test("a click suggests everything before anybody types", async () => {
  const user = await show(<Maker />);
  const field = screen.getByLabelText<HTMLInputElement>("Manufacturer");
  expect(suggested()).toEqual([]);
  await user.click(field);
  expect(suggested()).toEqual(["Vishay", "Yageo"]);
  await user.type(field, "Y");
  expect(suggested()).toEqual(["Yageo"]);
  await user.click(screen.getByRole("option", { name: "Yageo" }));
  expect(field.value).toBe("Yageo");
  expect(suggested()).toEqual([]);
});

test("without a suggestion the rest of the page stays in reach", async () => {
  const user = await show(
    <>
      <Maker />
      <Button>Save</Button>
    </>,
  );
  const field = screen.getByLabelText<HTMLInputElement>("Manufacturer");
  await user.type(field, "Y");
  expect(field.getAttribute("aria-expanded")).toBe("true");
  await user.type(field, "x");
  expect(field.getAttribute("aria-expanded")).toBe("false");
  expect(screen.getByRole("button", { name: "Save" })).toBeTruthy();
  await user.type(field, "{Backspace}");
  expect(suggested()).toEqual(["Yageo"]);
});

test("what was found for an earlier text stays in sight, but nobody gets it", async () => {
  const [pick, send] = [vi.fn(), vi.fn()];
  const user = await show(
    <form onSubmit={send}>
      <Maker late onPick={pick} />
    </form>,
  );
  const field = screen.getByLabelText<HTMLInputElement>("Manufacturer");
  await user.type(field, "V");
  expect(suggested()).toEqual(["Vishay", "Yageo"]);
  await user.keyboard("{ArrowDown}{ArrowDown}{Enter}");
  await user.click(screen.getByRole("option", { name: "Yageo" }));
  expect(field.value).toBe("V");
  expect(pick).not.toHaveBeenCalled();
  expect(send).not.toHaveBeenCalled();
});

function Slow({ found }: { found: Promise<string[]> }) {
  const [items, setItems] = useState<string[]>();
  useEffect(() => {
    found.then(setItems);
  }, [found]);
  return (
    <Suggest
      name="maker"
      label="Manufacturer"
      value=""
      onChange={() => {}}
      onSearch={() => {}}
      items={items}
      itemKey={String}
      itemText={String}
    />
  );
}

test.each([
  { does: "waits", sees: ["Vishay"] },
  { does: "goes on", sees: [] },
])("suggestions arrive late for somebody who $does", async ({ does, sees }) => {
  const found = Promise.withResolvers<string[]>();
  const user = await show(<Slow found={found.promise} />);
  await user.click(screen.getByLabelText("Manufacturer"));
  if (does === "goes on") await user.tab();
  await act(async () => found.resolve(["Vishay"]));
  expect(suggested()).toEqual(sees);
});

test("a text that was there already does not hide the others", async () => {
  const user = await show(<Maker known="Vishay" />);
  await user.click(screen.getByLabelText("Manufacturer"));
  expect(suggested()).toEqual(["Vishay", "Yageo"]);
});

test("a search is passed on after a pause", async () => {
  const search = vi.fn();
  const user = await show(<SearchField label="Number" value="" onChange={search} />);
  await user.type(screen.getByRole("searchbox"), "10k");
  expect(search).not.toHaveBeenCalled();
  await waitFor(() => expect(search).toHaveBeenCalledExactlyOnceWith("10k"));
});

test("a late search does not bring anybody back who chose a link", async () => {
  const search = vi.fn();
  const loading = new Promise((resolve) => setTimeout(resolve, 500));
  const user = await show(
    <>
      <SearchField label="Number" value="" onChange={search} />
      <Link to="/products">Products</Link>
    </>,
    loading,
  );
  await user.type(screen.getByRole("searchbox"), "10k");
  await user.click(screen.getByRole("link", { name: "Products" }));
  await screen.findByText("Another page");
  expect(search).not.toHaveBeenCalled();
});
