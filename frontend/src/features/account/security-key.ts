/** What the browser does with a security key. The sign-in page has a script of its own for it. */

/** Why the browser cannot use a key here. */
export function whyNoKeys(): string | undefined {
  if (!window.isSecureContext) return "Browsers allow security keys only on pages with https.";
  if (!window.PublicKeyCredential?.parseCreationOptionsFromJSON) {
    return "This browser cannot use security keys. Please use a current version of Chrome, Edge, Firefox or Safari.";
  }
  return undefined;
}

/** Shows the window of the browser that asks for the key, and waits until somebody touches it. */
export async function createKey(options: Record<string, unknown>) {
  const asked = options as unknown as PublicKeyCredentialCreationOptionsJSON;
  try {
    const publicKey = PublicKeyCredential.parseCreationOptionsFromJSON(asked);
    const made = await navigator.credentials.create({ publicKey });
    return { ...(made as PublicKeyCredential).toJSON() };
  } catch (error) {
    throw new Error(words((error as Error).name, asked.rp.id), { cause: error });
  }
}

function words(problem: string, host?: string): string {
  switch (problem) {
    case "InvalidStateError":
      return "This key is already registered.";
    case "SecurityError":
      return `Security keys work only at ${host}, not at this address.`;
    default:
      return "The key was not used. Please try again.";
  }
}
