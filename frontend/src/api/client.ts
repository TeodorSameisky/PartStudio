/** The one way to the server. Every request that fails becomes an ApiError with words to show. */
import createClient, { defaultPathSerializer, type Middleware } from "openapi-fetch";
import { inAddress } from "./part-number";
import type { NamedRef, Problem, paths } from "./schema";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fields: Record<string, string[]>;
  readonly rows: string[];
  readonly doubts: string[];
  readonly similar: NamedRef[];
  readonly choices: string[];
  readonly requestId: string;

  constructor(problem: Pick<Problem, "status" | "title"> & Partial<Problem>) {
    super(problem.detail || problem.title);
    this.name = "ApiError";
    this.status = problem.status;
    this.code = problem.code ?? "";
    this.fields = problem.fields ?? {};
    this.rows = problem.rows ?? [];
    this.doubts = problem.doubts ?? [];
    this.similar = problem.similar ?? [];
    this.choices = problem.choices ?? [];
    this.requestId = problem.request_id ?? "";
  }
}

async function problemOf(response: Response): Promise<ApiError> {
  const { status } = response;
  if (response.headers.get("Content-Type")?.includes("json")) {
    const problem: Partial<Problem> = await response.json();
    return new ApiError({ ...problem, status, title: problem.title ?? "This did not work." });
  }
  // The answer of a proxy in front of PartStudio, for example while a new version starts.
  return new ApiError({
    status,
    title:
      status === 413
        ? "The file is too large."
        : "PartStudio does not answer at the moment. Please try again.",
  });
}

function cookie(name: string): string {
  const found = document.cookie.split("; ").find((part) => part.startsWith(`${name}=`));
  return found ? decodeURIComponent(found.slice(name.length + 1)) : "";
}

export function csrfToken(): string {
  return cookie("csrftoken");
}

let signedOut = () => {};

/** What a page does when PartStudio does not know its person any more. */
export function whenSignedOut(action: () => void): void {
  signedOut = action;
}

const middleware: Middleware = {
  onRequest({ request }) {
    if (request.method !== "GET") request.headers.set("X-CSRFToken", csrfToken());
    return request;
  },
  async onResponse({ response }) {
    if (response.ok) return;
    if (response.status === 401) signedOut();
    throw await problemOf(response);
  },
  onError({ error }) {
    if (error instanceof DOMException && error.name === "AbortError") return;
    return new ApiError({
      status: 0,
      title: "PartStudio cannot be reached. Please check your connection and try again.",
    });
  },
};

export const api = createClient<paths>({
  baseUrl: window.location.origin,
  // Looked up for each request, so that tests can answer in place of the server.
  fetch: (request) => fetch(request),
  querySerializer: { array: { style: "form", explode: true } },
  pathSerializer: (path, { kpn, ...params }) =>
    defaultPathSerializer(path, { ...params, kpn: kpn && inAddress(String(kpn)) }),
});
api.use(middleware);

/** The content of a successful answer. Failed ones have already been thrown. */
export async function read<Data>(call: Promise<{ data?: Data }>): Promise<Data> {
  const { data } = await call;
  return data as Data;
}

/** Sends the fields as a form, because JSON cannot carry a file. A list repeats its field. */
export function asForm(fields: object): FormData {
  const form = new FormData();
  for (const [name, value] of Object.entries(fields)) {
    for (const one of Array.isArray(value) ? value : [value]) {
      if (one === null || one === undefined) continue;
      form.append(name, one instanceof Blob ? one : String(one));
    }
  }
  return form;
}

/** The description of the API has no type for files, it calls them strings. */
export function asUpload(file: File): string {
  return file as unknown as string;
}
