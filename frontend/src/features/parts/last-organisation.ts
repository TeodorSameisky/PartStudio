/** People mostly create parts for the same organisation, so the browser remembers it. */
const key = "partstudio.organisation";

export function lastOrganisation(): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null; // the browser stores nothing
  }
}

export function rememberOrganisation(id: string): void {
  try {
    localStorage.setItem(key, id);
  } catch {
    // Then the person chooses it again.
  }
}
