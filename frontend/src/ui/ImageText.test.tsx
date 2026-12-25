import { fireEvent, screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { ApiError } from "@/api";
import { press, show } from "@/test/show";
import { Button } from "./Button";
import { Form, useForm } from "./Form";
import { ImageText } from "./ImageText";
import { Notices } from "./Notices";

type Send = (values: { text: string; images: File[] }) => Promise<unknown>;

function Example({ send }: { send: Send }) {
  const form = useForm({ initial: { text: "", images: [] as File[] }, send });
  return (
    <Form form={form}>
      <ImageText {...form.field("text")} images={form.field("images")} label="Comment" optional />
      <Button type="submit">Send</Button>
      <Notices />
    </Form>
  );
}

const area = () => screen.getByRole<HTMLTextAreaElement>("textbox", { name: /Comment/ });
const shown = () => screen.queryAllByRole("img").map((image) => image.getAttribute("alt"));

function file(name: string, type = "image/png"): File {
  return new File([name], name, { type, lastModified: 1 });
}

/** What the browser hands over with a paste or a drop. The imitated one has nothing like it. */
function handed(files: File[], text = ""): DataTransfer {
  const types = [...(text ? ["text/plain", "text/html"] : []), "Files"];
  return { files, types, getData: () => text } as unknown as DataTransfer;
}

test("sends the images that were pasted, dropped and chosen", async () => {
  const send = vi.fn<Send>().mockResolvedValue({});
  const user = await show(<Example send={send} />);
  const [pasted, dropped, chosen] = [file("a.png"), file("b.jpg", "image/jpeg"), file("c.png")];
  await user.type(area(), "Look");
  await user.paste(handed([pasted]));
  fireEvent.drop(area(), { dataTransfer: handed([dropped]) });
  const chooser = document.querySelector<HTMLInputElement>("input[type=file]");
  if (chooser) await user.upload(chooser, [chosen, pasted]); // one of them a second time
  await waitFor(() => expect(shown()).toEqual(["1: a.png", "2: b.jpg", "3: c.png"]));
  expect(screen.getByRole("status").textContent).toBe("3 images");

  await press(user, "Remove image 2");
  await waitFor(() => expect(shown()).toEqual(["1: a.png", "2: c.png"]));
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Add images" }));
  await press(user, "Send");
  await waitFor(() => expect(send).toHaveBeenCalled());
  expect(send).toHaveBeenCalledExactlyOnceWith(
    { text: "Look", images: [pasted, chosen] },
    expect.anything(),
  );
});

test("cells of a spreadsheet are pasted as text, although a picture comes with them", async () => {
  const user = await show(<Example send={vi.fn<Send>()} />);
  await user.click(area());
  await user.paste(handed([file("cells.png")], "10k\t1 %"));
  expect(area().value).toBe("10k\t1 %");
  expect(shown()).toEqual([]);
});

test("says which files cannot be added and takes the others", async () => {
  await show(<Example send={vi.fn<Send>()} />);
  const files = [file("report.pdf", "application/pdf"), file("a.png")];
  fireEvent.drop(area(), { dataTransfer: handed(files) });
  expect(await screen.findAllByText("Only JPEG, PNG and WebP images can be added.")).not.toEqual(
    [],
  );
  await waitFor(() => expect(shown()).toEqual(["1: a.png"]));
  expect(area().getAttribute("aria-invalid")).toBe("false");
});

test("an image that the server refuses is named until it is removed", async () => {
  const detail = "Image 1: This picture has more than 50 megapixels.";
  const fields = { images: [detail] };
  const refused = new ApiError({ status: 422, title: detail, code: "invalid", fields });
  const user = await show(<Example send={vi.fn<Send>().mockRejectedValue(refused)} />);
  await user.click(area());
  await user.paste(handed([file("large.png")]));
  await press(user, "Send");
  await screen.findByRole("textbox", { name: /Comment/, description: detail });
  await waitFor(() => expect(document.activeElement).toBe(area()));
  await press(user, "Remove image 1");
  expect(screen.queryByText(detail)).toBeNull();
});
