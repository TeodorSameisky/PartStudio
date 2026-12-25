import { screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { queryClient, type SecurityKey, type Session } from "@/api";
import { sessionQuery } from "@/app/session";
import { securityKeysQuery } from "@/features/shared/queries";
import { answer, press, show } from "@/test/show";
import { SecurityKeys } from "./SecurityKeys";

const session = { username: "rescue", emergency: true } as Session;
const key: SecurityKey = {
  id: 7,
  name: "In the safe",
  added_at: "2026-12-01T10:00:00Z",
  last_used_at: null,
};
const options = { challenge: "abc", rp: { id: "plm.example.com", name: "PartStudio" } };

/** Stands in for the browser, which would ask for the key now. */
const create = vi.fn();

beforeEach(() => {
  create.mockResolvedValue({ toJSON: () => ({ id: "key" }) });
  vi.stubGlobal("isSecureContext", true);
  vi.stubGlobal("PublicKeyCredential", { parseCreationOptionsFromJSON: (json: unknown) => json });
  vi.stubGlobal("navigator", Object.create(navigator, { credentials: { value: { create } } }));
});

function showKeys(...keys: SecurityKey[]) {
  queryClient.setQueryData(sessionQuery.queryKey, session);
  queryClient.setQueryData(securityKeysQuery.queryKey, keys);
  return show(<SecurityKeys />);
}

async function add(user: Awaited<ReturnType<typeof showKeys>>) {
  await press(user, "Add a security key");
  await user.type(await screen.findByRole("textbox", { name: "Name" }), "In the safe");
  await user.type(screen.getByLabelText("Your password"), "secret");
  await press(user, "Add");
}

test("a key is asked for after the password and then registered", async () => {
  const user = await showKeys();
  expect(screen.getByText(/Your password alone is enough/)).toBeDefined();
  const requests = answer(
    { body: options },
    { status: 201, body: key },
    { body: session },
    {
      body: [key],
    },
  );
  await add(user);
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(create).toHaveBeenCalledExactlyOnceWith({ publicKey: options });
  expect(await requests[0]?.json()).toEqual({ password: "secret" });
  expect(await requests[1]?.json()).toEqual({ name: "In the safe", credential: { id: "key" } });
  expect(within(screen.getByRole("table")).getByText("In the safe")).toBeDefined();
  expect(screen.getByText(/Add a second one/)).toBeDefined();
});

test("nobody touches a key for a wrong password", async () => {
  const user = await showKeys(key);
  answer({ status: 422, body: { fields: { password: ["This password is not correct."] } } });
  await add(user);
  await waitFor(() =>
    expect(document.activeElement).toBe(
      screen.getByLabelText("Your password", { selector: "[aria-invalid=true]" }),
    ),
  );
  expect(screen.getByText("This password is not correct.")).toBeDefined();
  expect(create).not.toHaveBeenCalled();
});

test.each([
  ["InvalidStateError", "This key is already registered."],
  ["NotAllowedError", "The key was not used. Please try again."],
  ["SecurityError", "Security keys work only at plm.example.com, not at this address."],
])("%s of the browser is explained", async (name, text) => {
  const user = await showKeys();
  create.mockRejectedValue(new DOMException("Technical words", name));
  const requests = answer({ body: options });
  await add(user);
  expect((await screen.findByRole("alert")).textContent).toBe(text);
  expect(requests).toHaveLength(1);
});

test("a browser that cannot use keys says so before it asks for the password", async () => {
  vi.stubGlobal("isSecureContext", false);
  const user = await showKeys();
  await press(user, "Add a security key");
  const dialog = await screen.findByRole("dialog", { description: /only on pages with https/ });
  expect(within(dialog).queryByLabelText("Your password")).toBeNull();
});

test("password managers find the account, not the name of the key", async () => {
  const user = await showKeys();
  await press(user, "Add a security key");
  await screen.findByRole("dialog");
  const username = document.querySelector<HTMLInputElement>("input[autocomplete=username]");
  expect(username?.value).toBe("rescue");
});

test("a key is removed with the password", async () => {
  const user = await showKeys(key);
  const requests = answer({ status: 204 }, { body: session }, { body: [] });
  await press(user, "Remove In the safe");
  await screen.findByRole("dialog", { description: /password alone is enough/ });
  await user.type(screen.getByLabelText("Your password"), "secret");
  await press(user, "Remove");
  await waitFor(() => expect(screen.getByText(/No key yet/)).toBeDefined());
  expect(new URL(requests[0]?.url ?? "").pathname).toBe("/api/v1/session/security-keys/7/remove");
});
