import { expect, test } from "vitest";
import { fromAddress, inAddress } from "./part-number";

// The same pairs stand in backend/tests/interfaces/test_links.py. They must never change.
const addresses = {
  "1102-001": "1102-001",
  "R0603-10K-1": "R0603-10K-1",
  "C_4.7u": "C_4.7u",
  "C0805-1U/25": "C0805-1U~2F25",
  "10k 1%": "10k~201~25",
  "A+B#3?x=1&y": "A~2BB~233~3Fx~3D1~26y",
  "(old) 'x'!*~": "~28old~29~20~27x~27~21~2A~7E",
  "Größe Ω": "Gr~C3~B6~C3~9Fe~20~CE~A9",
};

test.each(Object.entries(addresses))("the address of %s never changes", (kpn, address) => {
  expect(inAddress(kpn)).toBe(address);
  expect(fromAddress(address)).toBe(kpn);
});

test.each(["10k 1%", "R~x", "A~", "Ω", "~FF"])("%s can stand there as it is", (typed) => {
  expect(fromAddress(typed)).toBe(typed);
});
