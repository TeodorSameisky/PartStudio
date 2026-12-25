import { formatClock } from "@/format";

/** When a job runs, in words. The server plans in UTC, people read their own time. */
export function whenOf(cron: string): string {
  const [minute = "", hour = "", ...days] = cron.split(" ");
  if (days.join(" ") !== "* * *" || !/^\d+$/.test(minute)) return cron;
  if (hour === "*") return "Every hour";
  const steps = /^\*\/(\d+)$/.exec(hour);
  if (steps) return `Every ${steps[1]} hours`;
  if (!/^\d+$/.test(hour)) return cron;
  const today = new Date();
  today.setUTCHours(Number(hour), Number(minute), 0, 0);
  return `Every day at ${formatClock(today.toISOString())}`;
}
