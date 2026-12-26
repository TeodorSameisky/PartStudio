import { QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { type ComponentDetail, type ItemVersionInfo, queryClient } from "@/api";
import { answer, press } from "@/test/show";
import { Panel } from "./Panel";

// --- KiCad, imitated ---------------------------------------------------------

interface Message {
  command: string;
  message_id: number;
  session_id: string;
  parameters: Record<string, unknown>;
  data: string;
}

let sent: Message[] = [];

const say = (message: object) =>
  act(async () => window.kiclient?.postMessage(JSON.stringify(message)));

const reply = ({ command, message_id }: Message, more: object = {}) =>
  say({ command, session_id: "s1", response_to: message_id, status: "OK", ...more });

/** The message that the page has sent last. */
async function heard(command: string): Promise<Message> {
  return waitFor(() => {
    const message = sent.at(-1);
    if (message?.command !== command) throw new Error(`KiCad has not heard ${command}`);
    return message;
  });
}

beforeEach(async () => {
  sent = [];
  vi.stubGlobal("navigator", { ...navigator, userAgent: "KiCad/11.0.1 WebView/Windows 11" });
  window.kicad = { postMessage: (text) => sent.push(JSON.parse(text)) };
  await say({ command: "NEW_SESSION", session_id: "s1", message_id: 1, status: "OK" });
});

afterEach(() => {
  sessionStorage.clear();
});

// --- The page ----------------------------------------------------------------

const rows = [
  { kpn: "2101-001", value: "UCC27517", description: "Gate driver" },
  { kpn: "2101/2", value: "TCAN1042", description: "CAN FD transceiver" },
];
const list = { items: rows, total: 2, page: 1, page_size: 50 };
const categories = [{ code: "2101", name: "Integrated circuits" }];
const signedOut = { status: 401, body: { title: "Please sign in.", code: "signed_out" } };

function open() {
  render(
    <QueryClientProvider client={queryClient}>
      <Panel />
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

test("a part goes to KiCad with the files that PartStudio made for it", async () => {
  const requests = answer(
    { body: list },
    { body: categories },
    { body: { library: "partstudio", data: "W10=" } },
  );
  const user = open();
  await screen.findByText("UCC27517");
  await press(user, "Place 2101/2 in the schematic");
  const message = await heard("PLACE_COMPONENT");
  expect(message).toMatchObject({
    session_id: "s1",
    parameters: { library: "partstudio" },
    data: "W10=",
  });
  expect(new URL(requests[2]?.url ?? "").pathname).toMatch(
    /^\/api\/v1\/kicad\/components\/.*\/files$/,
  );
  const place = screen.getByRole("button", { name: "Place 2101/2 in the schematic" });
  expect(place).toHaveProperty("disabled", true);
  await reply(message);
  await waitFor(() => expect(place).toHaveProperty("disabled", false));
  expect(screen.queryByRole("alert")).toBeNull();
});

test("what KiCad cannot do stands beside the part", async () => {
  answer({ body: list }, { body: categories }, { body: { library: "partstudio", data: "" } });
  const user = open();
  await screen.findByText("UCC27517");
  await press(user, "Place 2101-001 in the schematic");
  const message = await heard("PLACE_COMPONENT");
  await reply(message, { status: "ERROR", error_message: "Unable to write the footprint." });
  const row = screen.getByText("UCC27517").closest("li");
  const alert = await within(row as HTMLElement).findByRole("alert");
  expect(alert.textContent).toBe("Unable to write the footprint.");
});

test("details come when somebody opens a row", async () => {
  const symbol = { id: "1", item: "1", kind: "symbol", name: "UCC27517", drawing: "a" };
  const detail = {
    ...rows[0],
    category: "Integrated circuits",
    symbol: { ...symbol, symbol: { pins: [{}, {}], units: 1 }, footprint: null },
    footprint: null,
    pads: {},
    footprint_installed: false,
    values: [{ name: "Supply voltage", value: "18 V" }],
    mpns: [{ manufacturer: "Texas Instruments", mpn: "UCC27517DBVR" }],
  } as unknown as ComponentDetail & { symbol: ItemVersionInfo };
  const requests = answer({ body: list }, { body: categories }, { body: detail });
  const user = open();
  const summary = await screen.findByText("Gate driver");
  expect(requests).toHaveLength(2);
  await user.click(summary);
  expect(await screen.findByText("UCC27517DBVR", { exact: false })).toBeDefined();
  expect(screen.getByText("18 V")).toBeDefined();
  expect(screen.getByRole("img", { name: /UCC27517/ })).toBeDefined();
  expect(screen.queryByRole("link")).toBeNull();
});

test("the sign-in opens the browser", async () => {
  answer(signedOut, signedOut);
  const user = open();
  await user.click(await screen.findByRole("button", { name: "Sign in" }));
  const message = await heard("REMOTE_LOGIN");
  expect(message.parameters).toEqual({ interactive: true });
  await reply(message, { parameters: { authenticated: false, started: true } });
  expect(await screen.findByRole("button", { name: "Open the browser again" })).toBeDefined();
  expect(screen.getByRole("status").textContent).toMatch(/Go on in your browser/);
});

test("when KiCad still holds an old sign-in, one click is enough all the same", async () => {
  answer(signedOut, signedOut, signedOut, signedOut);
  const user = open();
  await user.click(await screen.findByRole("button", { name: "Sign in" }));
  await reply(await heard("REMOTE_LOGIN"), { parameters: { authenticated: true } });
  await waitFor(() => expect(sent.at(-1)?.parameters).toEqual({ sign_out: true }));

  // KiCad loads the page again, and it goes on by itself.
  sent = [];
  queryClient.clear();
  open();
  expect((await heard("REMOTE_LOGIN")).parameters).toEqual({ interactive: true });
  expect(sessionStorage).toHaveLength(0);
});

test("in a browser it says where the page belongs", () => {
  vi.stubGlobal("navigator", { ...navigator, userAgent: "Mozilla/5.0" });
  open();
  expect(screen.getByRole("heading").textContent).toBe("This page belongs in KiCad");
  expect(screen.getByRole("link").getAttribute("href")).toBe("/account/kicad");
});
