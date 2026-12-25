import { screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { ApiError } from "@/api";
import { press, show } from "@/test/show";
import { Button } from "./Button";
import { TextField } from "./Field";
import { Form, FormError, useForm } from "./Form";

type Send = (values: { name: string; unit: string }, button: string) => Promise<unknown>;

function Example({ send, done }: { send: Send; done?: () => void }) {
  const form = useForm({ initial: { name: "", unit: "Ω" }, send, ...(done && { done }) });
  return (
    <Form form={form}>
      <TextField {...form.field("name")} label="Name" optional />
      <TextField {...form.field("unit")} label="Unit" optional />
      <FormError form={form} />
      <Button type="submit" value="save">
        Save
      </Button>
      <Button type="submit" value="send">
        Send
      </Button>
    </Form>
  );
}

const refused = (fields: Record<string, string[]>, code = "invalid") =>
  new ApiError({ status: 422, title: "Please check the fields.", code, fields });

test("sends the values and says which button was pressed", async () => {
  const send = vi.fn<Send>().mockResolvedValue({});
  const done = vi.fn();
  const user = await show(<Example send={send} done={done} />);
  await user.type(screen.getByLabelText(/Name/), "Resistance");
  await press(user, "Send");
  await waitFor(() => expect(done).toHaveBeenCalled());
  expect(send).toHaveBeenCalledExactlyOnceWith({ name: "Resistance", unit: "Ω" }, "send");
});

test("shows an error at its field, goes there and forgets it after a correction", async () => {
  const send = vi.fn<Send>().mockRejectedValue(refused({ name: ["Enter a name."] }));
  const user = await show(<Example send={send} />);
  await press(user, "Save");
  const name = await screen.findByRole("textbox", { name: /Name/, description: "Enter a name." });
  await waitFor(() => expect(document.activeElement).toBe(name));
  expect(name.getAttribute("aria-invalid")).toBe("true");
  expect(screen.queryByRole("alert")).toBeNull();
  await user.type(name, "R");
  expect(name.getAttribute("aria-invalid")).toBe("false");
  expect(screen.queryByText("Enter a name.")).toBeNull();
});

test("keeps what was typed when the server refuses it", async () => {
  const send = vi.fn<Send>().mockRejectedValue(refused({ version: ["Somebody was faster."] }));
  const user = await show(<Example send={send} />);
  await user.type(screen.getByLabelText(/Name/), "Resistance");
  await press(user, "Save");
  // No field has this name, so the form itself has to say it.
  expect((await screen.findByRole("alert")).textContent).toContain("Somebody was faster.");
  expect(screen.getByLabelText<HTMLInputElement>(/Name/).value).toBe("Resistance");
});

test("a second click while it is sent changes nothing", async () => {
  let finish: (value: unknown) => void = () => {};
  const send = vi.fn<Send>().mockReturnValue(
    new Promise((resolve) => {
      finish = resolve;
    }),
  );
  const user = await show(<Example send={send} />);
  await press(user, "Save");
  await press(user, "Save");
  finish({});
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1));
});
