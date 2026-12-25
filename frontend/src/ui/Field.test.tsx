import { Link } from "@tanstack/react-router";
import { screen, waitFor } from "@testing-library/react";
import { useState } from "react";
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

function Maker() {
  const [name, setName] = useState("");
  return (
    <Suggest
      name="maker"
      label="Manufacturer"
      value={name}
      onChange={setName}
      items={[]}
      itemKey={String}
      itemText={String}
    />
  );
}

test("escape keeps the text of a field with suggestions", async () => {
  const user = await show(<Maker />);
  const field = screen.getByLabelText<HTMLInputElement>("Manufacturer");
  await user.type(field, "Vishay{Escape}{Escape}");
  expect(field.value).toBe("Vishay");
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
