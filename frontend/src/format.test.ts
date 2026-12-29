import { describe, expect, test } from "vitest";
import {
  count,
  formatDay,
  formatDayName,
  formatLengths,
  formatMoment,
  formatMoney,
  formatMonth,
  formatNumber,
  formatPrice,
  formatSize,
  isoDay,
  listed,
} from "./format";

describe("numbers", () => {
  test("keep every digit the server sent", () => {
    expect(formatNumber("12345678.000100")).toBe("12,345,678.000100");
    expect(formatNumber("-1234.5")).toBe("-1,234.5");
    expect(formatNumber("999")).toBe("999");
    expect(formatNumber(1000)).toBe("1,000");
  });

  test("money is rounded to cents, but small amounts stay visible", () => {
    expect(formatMoney("1234.567", "EUR")).toBe("1,234.57 EUR");
    expect(formatMoney("38.9", "EUR")).toBe("38.90 EUR");
    expect(formatMoney("0", "EUR")).toBe("0.00 EUR");
    expect(formatMoney("0.0041853", "EUR")).toBe("0.00419 EUR");
    expect(formatMoney("0.5", "EUR")).toBe("0.50 EUR");
    expect(formatMoney("-0.05", "EUR")).toBe("-0.05 EUR");
  });

  test("a price keeps its digits and has at least two decimals", () => {
    expect(formatPrice("38.9", "EUR")).toBe("38.90 EUR");
    expect(formatPrice("4", "USD")).toBe("4.00 USD");
    expect(formatPrice("0.00425", "EUR")).toBe("0.00425 EUR");
    expect(formatPrice("1250.5", "EUR")).toBe("1,250.50 EUR");
  });

  test("sizes of files", () => {
    expect(formatSize(512)).toBe("512 B");
    expect(formatSize(1536)).toBe("1.5 KB");
    expect(formatSize(10 * 1024 * 1024)).toBe("10 MB");
    expect(formatSize(5000 * 1024 ** 3)).toBe("5000 GB");
  });

  test("sizes of parts", () => {
    expect(formatLengths([1.6, 0.8, 0.45])).toBe("1.6 × 0.8 × 0.45 mm");
    expect(formatLengths([10, 4.8999999])).toBe("10 × 4.9 mm");
  });
});

describe("dates", () => {
  test("a day without a time is the same day everywhere", () => {
    expect(formatDay("2026-01-01")).toBe("1 Jan 2026");
    expect(formatMonth("2026-12-01")).toBe("December 2026");
  });

  test("a moment is shown in the time of the reader", () => {
    // The tests run in Berlin, so an evening in UTC can be the next day.
    expect(formatMoment("2026-12-24T23:30:00Z")).toBe("25 Dec 2026, 00:30");
    expect(isoDay(new Date("2026-12-24T23:30:00Z"))).toBe("2026-12-25");
  });

  test("days that are near have a name", () => {
    const now = new Date("2026-03-29T12:00:00"); // the night before was an hour shorter
    expect(formatDayName("2026-03-29", now)).toBe("Today");
    expect(formatDayName("2026-03-28", now)).toBe("Yesterday");
    // Whether a comma follows the weekday differs from browser to browser.
    expect(formatDayName("2026-03-27", now)).toMatch(/^Friday,? 27 March 2026$/);
  });
});

test("words around numbers and names", () => {
  expect(count(1, "part")).toBe("1 part");
  expect(count(1200, "part")).toBe("1,200 parts");
  expect(count(2, "category", "categories")).toBe("2 categories");
  expect(listed(["A"])).toBe("A");
  expect(listed(["A", "B", "C"])).toBe("A, B and C");
});
