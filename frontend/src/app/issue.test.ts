import { readFileSync } from "node:fs";
import { expect, test } from "vitest";
import { issueAddress } from "./issue";

const COMMIT = "0123456789abcdef0123456789abcdef01234567";
const form = (name: string) => readFileSync(`../.github/ISSUE_TEMPLATE/${name}.yml`, "utf8");

test("the address says which version and browser it is, and nothing about the page", () => {
  window.history.replaceState(null, "", "/parts/1102-001?q=secret");
  const address = new URL(issueAddress(COMMIT));
  window.history.replaceState(null, "", "/");
  expect(address.origin + address.pathname).toBe(
    "https://github.com/TeodorSameisky/PartStudio/issues/new/choose",
  );
  expect(Object.fromEntries(address.searchParams)).toEqual({
    version: COMMIT,
    browser: navigator.userAgent,
  });
});

test("GitHub's forms have a field for what is filled in", () => {
  expect(form("1-problem")).toContain("id: version\n");
  expect(form("1-problem")).toContain("id: browser\n");
  expect(form("2-feature")).toContain("id: version\n");
});
