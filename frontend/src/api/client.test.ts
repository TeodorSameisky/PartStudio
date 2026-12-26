import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { goToSignIn } from "@/app/session";
import { answer } from "@/test/show";
import { ApiError, api, asForm, read, whenSignedOut } from "./client";

const session = () => read(api.GET("/api/v1/session"));

async function failure(call: Promise<unknown>): Promise<ApiError> {
  const error = await call.catch((problem: unknown) => problem);
  if (error instanceof ApiError) return error;
  throw new Error(`Expected an ApiError, but got ${error}`);
}

beforeEach(() => {
  // biome-ignore lint/suspicious/noDocumentCookie: this is the cookie that Django sets
  document.cookie = "csrftoken=abc123";
});

afterEach(() => {
  vi.unstubAllGlobals();
});

test("only requests that change something carry the token", async () => {
  const requests = answer({ body: {} }, { body: { requested: true } });
  await session();
  await read(api.POST("/api/v1/jobs/{name}/run", { params: { path: { name: "files.check" } } }));
  expect(requests.map((request) => request.headers.get("X-CSRFToken"))).toEqual([null, "abc123"]);
  expect(new URL(requests[1]?.url ?? "").pathname).toBe("/api/v1/jobs/files.check/run");
});

test("a refusal says what is wrong and with which field", async () => {
  answer({
    status: 422,
    body: { title: "Please check the fields.", code: "invalid", fields: { name: ["Too long."] } },
  });
  const error = await failure(session());
  expect(error.message).toBe("Please check the fields.");
  expect([error.status, error.code, error.fields]).toEqual([
    422,
    "invalid",
    { name: ["Too long."] },
  ]);
});

test("the detail says more than the title", async () => {
  answer({ status: 409, body: { title: "Conflict", detail: "1102-001 is in review." } });
  expect((await failure(session())).message).toBe("1102-001 is in review.");
});

test("a proxy that answers for PartStudio is not quoted", async () => {
  const page = (status: number) =>
    vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(
        new Response("<html>nginx</html>", { status, headers: { "Content-Type": "text/html" } }),
      );
  page(502);
  expect((await failure(session())).message).toMatch(/does not answer at the moment/);
  page(413);
  expect((await failure(session())).message).toBe("The file is too large.");
});

test("a lost connection is explained", async () => {
  vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
  const error = await failure(session());
  expect(error.status).toBe(0);
  expect(error.message).toMatch(/check your connection/);
});

test("whoever is signed out comes back to the same page after signing in", async () => {
  const assign = vi.fn();
  vi.stubGlobal("location", { ...window.location, pathname: "/parts", search: "?q=10k", assign });
  whenSignedOut(goToSignIn);
  answer({ status: 401, body: { title: "Please sign in.", code: "signed_out" } });
  await failure(session());
  expect(assign).toHaveBeenCalledWith("/accounts/login/?next=%2Fparts%3Fq%3D10k");
  whenSignedOut(() => {});
});

test("a list of files repeats its field", () => {
  const images = [new File(["1"], "1.png"), new File(["2"], "2.png")];
  const form = asForm({ images, others: [] });
  expect(form.getAll("images")).toEqual(images);
  expect(form.has("others")).toBe(false);
});

test("a form carries files and leaves out what is empty", () => {
  const file = new File(["KPN"], "bom.csv");
  const form = asForm({ version: 3, file, note: null, reason: undefined, text: "" });
  expect([...form.keys()]).toEqual(["version", "file", "text"]);
  expect(form.get("version")).toBe("3");
  expect(form.get("file")).toBeInstanceOf(File);
});
