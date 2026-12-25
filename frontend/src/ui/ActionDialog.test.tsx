import { screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { ApiError } from "@/api";
import { press, show } from "@/test/show";
import { ActionDialog } from "./ActionDialog";
import { Button } from "./Button";

const dialog = (send: (reason: string) => Promise<unknown>) => (
  <ActionDialog
    trigger={<Button>Reject</Button>}
    title="Reject this part?"
    button="Reject it"
    bad
    send={send}
  />
);

test("asks for the reason, sends it and closes", async () => {
  const send = vi.fn().mockResolvedValue({});
  const user = await show(dialog(send));
  await press(user, "Reject");
  await screen.findByRole("dialog", { name: "Reject this part?" });
  const reason = screen.getByRole("textbox", { name: "Reason" });
  await waitFor(() => expect(document.activeElement).toBe(reason));
  await user.type(reason, "Too expensive");
  await press(user, "Reject it");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(send).toHaveBeenCalledExactlyOnceWith("Too expensive");
});

test("stays open with the text when the server refuses", async () => {
  const send = vi.fn().mockRejectedValue(
    new ApiError({
      status: 422,
      title: "Please check the fields.",
      fields: { text: ["Say why."] },
    }),
  );
  const user = await show(dialog(send));
  await press(user, "Reject");
  await user.type(await screen.findByRole("textbox", { name: "Reason" }), "x");
  await press(user, "Reject it");
  const reason = await screen.findByRole("textbox", { name: "Reason", description: "Say why." });
  expect((reason as HTMLTextAreaElement).value).toBe("x");
});

test("Escape closes it and leads back to the button", async () => {
  const user = await show(dialog(vi.fn()));
  await press(user, "Reject");
  await screen.findByRole("dialog");
  await user.keyboard("{Escape}");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await waitFor(() =>
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Reject" })),
  );
});
