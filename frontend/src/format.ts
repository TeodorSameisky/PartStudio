/** Numbers, dates and money, written the same way everywhere. */
const day = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
const monthName = new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric" });
const moment = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});
const clock = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit" });
const weekday = new Intl.DateTimeFormat("en-GB", {
  weekday: "long",
  day: "numeric",
  month: "long",
  year: "numeric",
});
const whole = new Intl.NumberFormat("en-GB");

/** A date without a time ("2026-12-25") is that day in every time zone. */
function dateOf(value: string): Date {
  return new Date(value.length === 10 ? `${value}T00:00` : value);
}

export function formatDay(value: string): string {
  return day.format(dateOf(value));
}

/** The month of a day: "December 2026". */
export function formatMonth(value: string): string {
  return monthName.format(dateOf(value));
}

export function formatMoment(value: string): string {
  return moment.format(dateOf(value));
}

export function formatClock(value: string): string {
  return clock.format(dateOf(value));
}

/** Today, yesterday or the full date, for lists that are grouped by day. */
export function formatDayName(value: string, now = new Date()): string {
  const date = dateOf(value);
  const midnight = (moment: Date) =>
    new Date(moment.getFullYear(), moment.getMonth(), moment.getDate()).getTime();
  const days = Math.round((midnight(now) - midnight(date)) / 86_400_000);
  if (days === 0) return "Today";
  return days === 1 ? "Yesterday" : weekday.format(date);
}

export function isoDay(date = new Date()): string {
  const month = String(date.getMonth() + 1).padStart(2, "0");
  return `${date.getFullYear()}-${month}-${String(date.getDate()).padStart(2, "0")}`;
}

/** Decimal numbers arrive as text and stay text, so no digit is ever rounded away. */
export function formatNumber(value: string | number): string {
  const [integer = "", decimals] = String(value).split(".");
  const negative = integer.startsWith("-") ? "-" : "";
  const grouped = integer.replace("-", "").replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return negative + grouped + (decimals ? `.${decimals}` : "");
}

/** Prices of parts can be far below a cent, so small amounts keep three significant digits. */
export function formatMoney(value: string, currency: string): string {
  const amount = Number(value);
  const size = Math.abs(amount);
  const digits = size === 0 || size >= 1 ? 2 : Math.max(2, 2 - Math.floor(Math.log10(size)));
  const rounded = amount.toFixed(Math.min(digits, 8)).replace(/(\.\d\d+?)0+$/, "$1");
  return `${formatNumber(rounded)} ${currency}`;
}

/** A price as somebody entered it, with all of its digits and at least two decimals. */
export function formatPrice(value: string, currency: string): string {
  const [integer, decimals = ""] = value.split(".");
  return `${formatNumber(`${integer}.${decimals.padEnd(2, "0")}`)} ${currency}`;
}

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB"];
  let size = bytes / 1024;
  let unit = 0;
  while (size >= 1024 && unit < units.length - 1) {
    size /= 1024;
    unit += 1;
  }
  return `${size < 10 ? size.toFixed(1) : Math.round(size)} ${units[unit]}`;
}

/** The size of a part: "1.6 × 0.8 × 0.45 mm". */
export function formatLengths(lengths: readonly number[]): string {
  return `${lengths.map((one) => Number(one.toFixed(2))).join(" × ")} mm`;
}

/** "1 part", "2 parts", "1,200 parts". */
export function count(number: number, one: string, many = `${one}s`): string {
  return `${whole.format(number)} ${number === 1 ? one : many}`;
}

/** "A", "A and B", "A, B and C". */
export function listed(names: readonly string[]): string {
  return new Intl.ListFormat("en-GB", { type: "conjunction" }).format(names);
}
