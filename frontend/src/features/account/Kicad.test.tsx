import { act, screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { type Computer, type KicadAccess, queryClient, type Session } from "@/api";
import { sessionQuery } from "@/app/session";
import { kicadQuery } from "@/features/shared/queries";
import { answer, press, show } from "@/test/show";
import { Kicad } from "./Kicad";

const session = {
  ai_clients: false,
  privileges: ["part.view", "cad.download"],
} as unknown as Session;
const laptop: Computer = {
  id: "1",
  name: "Laptop",
  person: { id: "2", name: "Ada", picture: null },
  created_at: "2026-12-01T10:00:00Z",
  last_used_at: null,
  program: "",
};
const access: KicadAccess = {
  version: 11,
  parts: 1204,
  package: null,
  sign_in_days: 30,
  computers: [],
  address: "https://plm.example.com",
  panel: null,
};

function showKicad(changes: Partial<KicadAccess> = {}) {
  queryClient.setQueryData(sessionQuery.queryKey, session);
  queryClient.setQueryData(kicadQuery.queryKey, { ...access, ...changes });
  return show(<Kicad />);
}

test("after the name come the steps, with the address and the file of this computer", async () => {
  const user = await showKicad();
  const requests = answer(
    {
      status: 201,
      body: {
        computer: laptop,
        settings_file: "https://plm.example.com/kicad/ps_1/PartStudio.kicad_httplib",
        repository: "https://plm.example.com/kicad/ps_1/repository.json",
      },
    },
    { body: session },
    { body: { ...access, computers: [laptop] } },
  );
  await press(user, "Connect a computer");
  await user.type(await screen.findByRole("textbox", { name: "Name of the computer" }), "Laptop");
  await press(user, "Connect");
  const dialog = await screen.findByRole("dialog", { name: "Set up KiCad on Laptop" });
  expect(await requests[0]?.json()).toEqual({ name: "Laptop" });
  expect(
    within(dialog).getByText("https://plm.example.com/kicad/ps_1/repository.json"),
  ).toBeDefined();
  expect(
    within(dialog)
      .getByRole("link", { name: /PartStudio.kicad_httplib/ })
      .getAttribute("href"),
  ).toBe("https://plm.example.com/kicad/ps_1/PartStudio.kicad_httplib");
  expect(document.activeElement).toBe(within(dialog).getByRole("list"));
  await press(user, "Done");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(within(screen.getByRole("table")).getByText("Laptop")).toBeDefined();
  // The next computer starts with its name again.
  await press(user, "Connect a computer");
  expect(await screen.findByRole("dialog", { name: "Connect a computer" })).toBeDefined();
});

test("it says what KiCad gets", async () => {
  await showKicad({
    package: {
      version: "2026.12.251708",
      made_at: "2026-12-25T17:08:00Z",
      symbols: 1,
      footprints: 12,
      size: 100,
    },
  });
  expect(screen.getByText("1,204")).toBeDefined();
  expect(screen.getByText(/2026\.12\.251708/)).toBeDefined();
  expect(screen.getByText(/30 days/)).toBeDefined();
});

test("the panel in KiCad needs only the address, and can be disconnected", async () => {
  const user = await showKicad();
  expect(screen.getByText("Not connected.")).toBeDefined();
  await press(user, "Set up the panel");
  const dialog = await screen.findByRole("dialog", { name: "Set up the panel" });
  expect(within(dialog).getByText("https://plm.example.com")).toBeDefined();
  await waitFor(() => expect(document.activeElement).toBe(within(dialog).getByRole("list")));
  await press(user, "Done");

  const panel = {
    id: "9",
    person: laptop.person,
    created_at: "2026-12-24T09:00:00Z",
    last_used_at: "2026-12-25T09:00:00Z",
  };
  act(() => queryClient.setQueryData(kicadQuery.queryKey, { ...access, panel }));
  expect(await screen.findByText("25 Dec 2026")).toBeDefined();
  const requests = answer({ status: 204 }, { body: session }, { body: access });
  await press(user, "Disconnect the panel");
  await press(user, "Disconnect");
  expect(await screen.findByText("Not connected.")).toBeDefined();
  expect([requests[0]?.method, new URL(requests[0]?.url ?? "").pathname]).toEqual([
    "DELETE",
    "/api/v1/connections/9",
  ]);
});
