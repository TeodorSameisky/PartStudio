import { expect, test } from "vitest";
import { example } from "./pattern";

test.each([
  ["{category}-###", "1102-001"],
  ["R-#####", "R-00001"],
  ["#", "1"],
  ["B{category}.##", "B1102.01"],
])("%s gives %s", (pattern, first) => {
  expect(example(pattern)).toBe(first);
});
