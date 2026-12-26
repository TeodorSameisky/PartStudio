import { fireEvent, screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { ApiError } from "@/api";
import { press, show } from "@/test/show";
import { Button } from "@/ui/Button";
import { type Answers, UploadArea } from "./Upload";

type Send = (files: File[], answers: Answers) => Promise<string>;

const files = [new File(["1"], "U.kicad_sym"), new File(["2"], "SO.kicad_mod")];
const drop = () =>
  fireEvent.drop(screen.getByText("The CAD data"), { dataTransfer: { files, types: ["Files"] } });

const asks = (more: { choices?: string[]; doubts?: string[] }) =>
  new ApiError({ status: 409, title: "Please confirm", code: "needs_confirmation", ...more });

function area(send: Send, done?: (answer: string) => void) {
  return show(
    <UploadArea send={send} done={done}>
      {(choose) => (
        <>
          <p>The CAD data</p>
          <Button onClick={choose}>Upload files</Button>
        </>
      )}
    </UploadArea>,
  );
}

test("files are sent as soon as they are there", async () => {
  const send = vi.fn<Send>().mockResolvedValue("saved");
  const done = vi.fn();
  const user = await area(send, done);
  const chooser = document.querySelector<HTMLInputElement>("input[type=file]");
  if (chooser) await user.upload(chooser, files);
  await waitFor(() => expect(done).toHaveBeenCalled());
  expect(done.mock.lastCall?.[0]).toBe("saved");
  expect(send).toHaveBeenCalledExactlyOnceWith(files, {});
});

test("the answers to all questions go with the same files", async () => {
  const send = vi
    .fn<Send>()
    .mockRejectedValueOnce(asks({ choices: ["LM358", "LM324"] }))
    .mockRejectedValueOnce(asks({ doubts: ["SO is another footprint."] }))
    .mockResolvedValue("saved");
  const user = await area(send);
  drop();
  await screen.findByRole("dialog", { name: "Which symbol is it?" });
  await user.selectOptions(screen.getByRole("combobox", { name: "Symbol" }), "LM324");
  await press(user, "Use it");
  await screen.findByText("SO is another footprint.");
  await press(user, "Keep what the library has");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(send.mock.calls).toEqual([
    [files, {}],
    [files, { symbol: "LM324" }],
    [files, { symbol: "LM324", same_name: "keep" }],
  ]);
});

test("without an answer nothing happens, and the files can be sent again", async () => {
  const send = vi.fn<Send>().mockRejectedValue(asks({ doubts: ["SO is another footprint."] }));
  const user = await area(send);
  drop();
  await screen.findByRole("dialog");
  await press(user, "Close");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(send).toHaveBeenCalledOnce();
  drop();
  await screen.findByRole("dialog");
  expect(send.mock.lastCall).toEqual([files, {}]);
});

test("a file that cannot be used is explained until the next try", async () => {
  const refused = new ApiError({ status: 422, title: "SO.kicad_mod has no pads." });
  const send = vi.fn<Send>().mockRejectedValueOnce(refused).mockResolvedValue("saved");
  await area(send);
  drop();
  await screen.findByText("SO.kicad_mod has no pads.");
  drop();
  await waitFor(() => expect(screen.queryByText("SO.kicad_mod has no pads.")).toBeNull());
});
