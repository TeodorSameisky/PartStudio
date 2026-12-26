import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { ApiError } from "@/api";
import { press, show } from "@/test/show";
import { Button } from "./Button";
import { FilesField } from "./FilesField";
import { Form, useForm } from "./Form";

type Send = (values: { files: File[] }) => Promise<unknown>;

function Example({ send }: { send: Send }) {
  const form = useForm({ initial: { files: [] as File[] }, send });
  return (
    <Form form={form}>
      <FilesField {...form.field("files")} label="Files" hint="STEP files" />
      <Button type="submit">Send</Button>
    </Form>
  );
}

const area = () => screen.getByRole("group", { name: "Files", description: "STEP files" });
const shown = () =>
  within(area())
    .queryAllByRole("listitem")
    .map((item) => item.firstElementChild?.textContent);

const file = (name: string, content = name) => new File([content], name);
const drop = (...files: File[]) =>
  fireEvent.drop(within(area()).getByText("or drop them here"), {
    dataTransfer: { files, types: ["Files"] },
  });

test("files are chosen and dropped, and a corrected one replaces the first", async () => {
  const send = vi.fn<Send>().mockResolvedValue({});
  const user = await show(<Example send={send} />);
  const [wrong, right, other] = [file("a.step", "wrong"), file("a.step", "right"), file("b.step")];
  const chooser = document.querySelector<HTMLInputElement>("input[type=file]");
  if (chooser) await user.upload(chooser, wrong);
  drop(other, right);
  await waitFor(() => expect(shown()).toEqual(["a.step", "b.step"]));
  await press(user, "Send");
  await waitFor(() => expect(send).toHaveBeenCalled());
  expect(send.mock.lastCall?.[0].files).toEqual([right, other]);
  expect(send.mock.lastCall?.[0].files[0]).toBe(right);
});

test("a file can be removed, and the keyboard stays in the field", async () => {
  const user = await show(<Example send={vi.fn<Send>()} />);
  drop(file("a.step"), file("b.step"));
  await waitFor(() => expect(shown()).toHaveLength(2));
  await press(user, "Remove a.step");
  await waitFor(() => expect(shown()).toEqual(["b.step"]));
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Add files" }));
});

test("text that is dropped is no file", async () => {
  await show(<Example send={vi.fn<Send>()} />);
  const dataTransfer = { files: [], types: ["text/plain"] };
  // `true`: the browser may do with it what it likes.
  expect(fireEvent.drop(area().querySelector("div") ?? area(), { dataTransfer })).toBe(true);
  expect(shown()).toEqual([]);
});

test("what the server says about the files stands at the field", async () => {
  const fields = { files: ["b.step cannot be read."] };
  const refused = new ApiError({ status: 422, title: "No", code: "invalid", fields });
  const user = await show(<Example send={vi.fn<Send>().mockRejectedValue(refused)} />);
  drop(file("b.step"));
  await press(user, "Send");
  await within(area()).findByText("b.step cannot be read.");
});
