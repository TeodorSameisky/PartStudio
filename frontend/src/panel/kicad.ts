/**
 * The conversation with KiCad around the page. KiCad calls `window.kiclient` with every message for
 * the page, and gets those of the page through `window.kicad`. Both are JSON as text. The first
 * message comes when KiCad has loaded the page, and names the session that all others belong to.
 */
import { api, read } from "@/api";

const VERSION = 1; // of the messages
const PATIENCE = 30_000; // ms
const AGAIN = "sign-in-again";

type Values = Record<string, unknown>;

interface Message {
  command: string;
  session_id: string;
  response_to?: number;
  status?: "OK" | "ERROR";
  parameters?: Values;
  error_message?: string;
}

declare global {
  interface Window {
    kiclient?: { postMessage: (message: string) => void };
    /** Comes from KiCad, but only shortly after the page was loaded. */
    kicad?: { postMessage: (message: string) => void };
  }
}

const first = Promise.withResolvers<string>();
let session = first.promise;
let last = 0;
const asked = new Map<number, PromiseWithResolvers<Values>>();

function receive(text: string): void {
  const message: Message = JSON.parse(text);
  if (message.command === "NEW_SESSION") {
    first.resolve(message.session_id);
    session = Promise.resolve(message.session_id);
    return;
  }
  const question = asked.get(message.response_to ?? 0);
  asked.delete(message.response_to ?? 0);
  if (message.status === "ERROR") {
    question?.reject(new Error(message.error_message || "KiCad could not do this."));
  } else {
    question?.resolve(message.parameters ?? {});
  }
}

window.kiclient = { postMessage: receive };

/** Without KiCad the page can show nothing useful. Browsers tell what they are themselves. */
export const isInKicad = () => navigator.userAgent.startsWith("KiCad/");

function soon<Value>(answer: Promise<Value>): Promise<Value> {
  return new Promise((resolve, reject) => {
    const silence = "KiCad does not answer. Please use its button “Reload current provider page”.";
    const timer = setTimeout(() => reject(new Error(silence)), PATIENCE);
    answer.then(resolve, reject).finally(() => clearTimeout(timer));
  });
}

async function ask(command: string, parameters: Values, data = ""): Promise<Values> {
  const session_id = await soon(session);
  const message_id = ++last;
  const answer = Promise.withResolvers<Values>();
  asked.set(message_id, answer);
  const message = { version: VERSION, session_id, message_id, command, parameters, data };
  window.kicad?.postMessage(JSON.stringify(message));
  return soon(answer.promise);
}

/**
 * KiCad opens the browser for it, and loads this page again afterwards. It believes that somebody
 * is signed in as long as its own token lasts, even if they were disconnected in PartStudio. Then
 * it has to sign out first, which also loads the page again.
 */
export async function signIn(): Promise<void> {
  const { authenticated } = await ask("REMOTE_LOGIN", { interactive: true });
  if (!authenticated) return;
  sessionStorage.setItem(AGAIN, "yes");
  await ask("REMOTE_LOGIN", { sign_out: true });
}

/** Is this the page after such a sign-out? Then nobody has to click a second time. */
export function wantsSignIn(): boolean {
  const wants = sessionStorage.getItem(AGAIN) !== null;
  sessionStorage.removeItem(AGAIN);
  return wants;
}

/** Hands a part over with its symbol and its footprint. Then it is at the pointer in KiCad. */
export async function place(kpn: string): Promise<void> {
  const { library, data } = await read(
    api.GET("/api/v1/kicad/components/{kpn}/files", { params: { path: { kpn } } }),
  );
  await ask("PLACE_COMPONENT", { library }, data);
}
