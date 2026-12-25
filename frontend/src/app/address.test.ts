import { expect, test } from "vitest";
import {
  oneOf,
  page,
  parseSearch,
  someOf,
  stringifySearch,
  text,
  texts,
  whole,
  yes,
  yesOrNo,
} from "./address";

test("an address stays readable and leads back to the same search", () => {
  const search = { q: "10k 1%", value: ["R:>4k7", "P:0603"], page: 2, active: false };
  const address = stringifySearch(search);
  expect(address).toBe("?q=10k+1%25&value=R%3A%3E4k7&value=P%3A0603&page=2&active=false");
  expect(parseSearch(address)).toEqual({
    q: "10k 1%",
    value: ["R:>4k7", "P:0603"],
    page: "2",
    active: "false",
  });
});

test("what is not set does not appear in the address", () => {
  expect(stringifySearch({ q: "", page: undefined, tag: [], sort: null })).toBe("");
  expect(parseSearch("")).toEqual({});
});

test("nonsense in an address is left out", () => {
  expect(text("")).toBeUndefined();
  expect(text(["first", "second"])).toBe("first");
  expect(texts("one")).toEqual(["one"]);
  expect(texts(["", 5])).toBeUndefined();
  expect(whole("abc")).toBeUndefined();
  expect(whole("-3")).toBeUndefined();
  expect(whole("2.5")).toBeUndefined();
  expect(whole("250")).toBe(250);
});

test("the first page has no number", () => {
  expect(page("1")).toBeUndefined();
  expect(page(3)).toBe(3);
});

test("yes, no and no answer are three different things", () => {
  expect([yes("true"), yes(true), yes("false"), yes("1")]).toEqual([
    true,
    true,
    undefined,
    undefined,
  ]);
  expect([yesOrNo("true"), yesOrNo("false"), yesOrNo("maybe")]).toEqual([true, false, undefined]);
});

test("only known choices are accepted", () => {
  const states = { draft: "Draft", approved: "Approved" };
  expect(oneOf("draft", states)).toBe("draft");
  expect(oneOf("toString", states)).toBeUndefined();
  expect(someOf(["draft", "lost"], states)).toEqual(["draft"]);
  expect(someOf("lost", states)).toBeUndefined();
});
