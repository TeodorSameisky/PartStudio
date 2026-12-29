import { formatClock } from "@/format";

/** When a job runs, in words. The server plans in UTC, people read their own time. */
export function whenOf(cron: string): string {
  const [minute = "", hour = "", ...days] = cron.split(" ");
  if (days.join(" ") !== "* * *") return cron;
  if (hour === "*" && stepOf(minute)) return `Every ${stepOf(minute)} minutes`;
  if (!/^\d+$/.test(minute)) return cron;
  if (hour === "*") return "Every hour";
  if (stepOf(hour)) return `Every ${stepOf(hour)} hours`;
  if (!/^\d+$/.test(hour)) return cron;
  const today = new Date();
  today.setUTCHours(Number(hour), Number(minute), 0, 0);
  return `Every day at ${formatClock(today.toISOString())}`;
}

// The number behind "*/".
function stepOf(field: string): string | undefined {
  return /^\*\/(\d+)$/.exec(field)?.[1];
}
