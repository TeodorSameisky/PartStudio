import { formatDay, formatMoment } from "@/format";

/** A date. The exact time is there for those who need it. */
export function Day({ at }: { at: string }) {
  return (
    <time dateTime={at} title={at.length > 10 ? formatMoment(at) : undefined}>
      {formatDay(at)}
    </time>
  );
}

export function Moment({ at }: { at: string }) {
  return <time dateTime={at}>{formatMoment(at)}</time>;
}
