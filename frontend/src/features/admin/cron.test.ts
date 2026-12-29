import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { whenOf } from "./cron";

beforeEach(() => {
  vi.useFakeTimers({ now: new Date("2026-12-25T12:00:00Z") });
});

afterEach(() => {
  vi.useRealTimers();
});

test("schedules in words and in the time of the reader", () => {
  expect(whenOf("0 2 * * *")).toBe("Every day at 03:00");
  expect(whenOf("15 */6 * * *")).toBe("Every 6 hours");
  expect(whenOf("5 * * * *")).toBe("Every hour");
  expect(whenOf("*/30 * * * *")).toBe("Every 30 minutes");
});

test("anything else is shown as it is", () => {
  expect(whenOf("0 2 * * 1")).toBe("0 2 * * 1");
  expect(whenOf("*/5 2 * * *")).toBe("*/5 2 * * *");
  expect(whenOf("0 2-4 * * *")).toBe("0 2-4 * * *");
});
