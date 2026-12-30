import { createHash, randomBytes } from "node:crypto";
import { type Browser, expect, type Page } from "@playwright/test";
import { button, complaints, heading, waitingProgram } from "./test";

interface Message {
  command: string;
  message_id: number;
  session_id: string;
  parameters: Record<string, unknown>;
  data: string;
}

/** The files that KiCad gets with this message, by their type. */
export function placed({ data }: Message): Map<string, string> {
  const text = (data: string) => Buffer.from(data, "base64").toString();
  const files: { type: string; content: string }[] = JSON.parse(text(data));
  return new Map(files.map(({ type, content }) => [type, text(content)]));
}

/** Plays KiCad with its panel “Remote Symbols”, as far as PartStudio notices anything of it. */
export class Kicad {
  readonly page: Page;
  readonly errors: string[];
  private token = "";
  private session = "";
  private readonly messages: Message[] = [];

  private constructor(page: Page) {
    this.page = page;
    this.errors = complaints(page);
  }

  static async start(browser: Browser): Promise<Kicad> {
    const context = await browser.newContext({
      userAgent: "KiCad/11.0.1 WebView/Windows 11",
      viewport: { width: 380, height: 760 },
    });
    const kicad = new Kicad(await context.newPage());
    await kicad.page.exposeFunction("toKicad", (text: string) =>
      kicad.messages.push(JSON.parse(text)),
    );
    await kicad.page.addInitScript(() => {
      const { toKicad } = window as unknown as { toKicad: (text: string) => void };
      window.kicad = { postMessage: toKicad };
    });
    await kicad.load();
    return kicad;
  }

  /** Whenever it shows the page, it asks for everything anew. Only the cookies stay. */
  async load() {
    const { page } = this;
    const provider = await (await page.request.get("/.well-known/kicad-remote-provider")).json();
    let address = provider.panel_url;
    if (this.token) {
      const started = await page.request.post(provider.session_bootstrap_url, {
        data: { access_token: this.token, next_url: provider.panel_url },
      });
      if (started.ok()) address = (await started.json()).nonce_url;
    }
    await page.goto(address);
    this.session = randomBytes(8).toString("hex");
    await this.say({
      command: "NEW_SESSION",
      message_id: 1,
      status: "OK",
      parameters: { client_name: "KiCad", supported_versions: [1] },
    });
  }

  private say(message: object) {
    const text = JSON.stringify({ version: 1, session_id: this.session, ...message });
    return this.page.evaluate((text) => window.kiclient?.postMessage(text), text);
  }

  /** The next message of the page. */
  async hears(command: string): Promise<Message> {
    await expect.poll(() => this.messages[0]?.command).toBe(command);
    const message = this.messages.shift() as Message;
    expect(message.session_id).toBe(this.session);
    return message;
  }

  answers({ command, message_id }: Message, parameters: object = {}) {
    return this.say({ command, message_id: 2, response_to: message_id, status: "OK", parameters });
  }

  /** Opens the browser of a person, who agrees there. */
  async signIn(person: Page) {
    const { request } = this.page;
    const provider = await (await request.get("/.well-known/kicad-remote-provider")).json();
    const server = await (await request.get(provider.auth.metadata_url)).json();
    const secret = randomBytes(48).toString("base64url");
    const program = await waitingProgram("/oauth/callback", "Back in KiCad");
    const query = new URLSearchParams({
      response_type: "code",
      client_id: provider.auth.client_id,
      redirect_uri: program.address,
      scope: provider.auth.scopes.join(" "),
      state: "42",
      code_challenge: createHash("sha256").update(secret).digest("base64url"),
      code_challenge_method: "S256",
    });
    await person.goto(`${server.authorization_endpoint}?${query}`);
    await expect(heading(person, "Connect KiCad?")).toBeVisible();
    await button(person, "Connect").click();
    await expect(person.getByText("Back in KiCad")).toBeVisible();
    program.stop();
    const tokens = await request.post(server.token_endpoint, {
      form: {
        grant_type: "authorization_code",
        code: new URL(person.url()).searchParams.get("code") ?? "",
        redirect_uri: program.address,
        client_id: provider.auth.client_id,
        code_verifier: secret,
      },
    });
    this.token = (await tokens.json()).access_token;
    await this.load();
  }

  /** With the button in its settings. PartStudio is not told about it. */
  async signOut() {
    this.token = "";
    await this.load();
  }
}
