import type { UseQueryResult } from "@tanstack/react-query";
import { CircleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { classes } from "./classes";
import styles from "./Feedback.module.css";

/** Appears only when something takes longer, so quick answers do not flicker. */
export function Loading({ children = "Loading…" }: { children?: ReactNode }) {
  return (
    <p className={styles.loading}>
      <span className={styles.ring} aria-hidden />
      {children}
    </p>
  );
}

/** The same in a line that is there already, such as a field for searching. */
export function Busy() {
  return <span className={classes(styles.ring, styles.late)} aria-hidden />;
}

/** What went wrong and, where the server said so, in which rows. */
export function ErrorText({
  error,
  message = error instanceof Error ? error.message : "This did not work.",
  children,
}: {
  error: unknown;
  message?: string;
  children?: ReactNode;
}) {
  if (!error) return null;
  const rows = (error as { rows?: string[] }).rows ?? [];
  return (
    <div role="alert" className={styles.problem}>
      <CircleAlert size={16} aria-hidden />
      <div>
        <p>{message}</p>
        {rows.length > 0 && (
          <ul>
            {rows.map((row) => (
              <li key={row}>{row}</li>
            ))}
          </ul>
        )}
        {children}
      </div>
    </div>
  );
}

/** A part of a page that loads for itself, so that a problem there does not stop the page. */
export function Loaded<Data>({
  query,
  children,
}: {
  query: Pick<UseQueryResult<Data>, "data" | "error">;
  children: (data: Data) => ReactNode;
}) {
  if (query.data !== undefined) return children(query.data);
  return query.error ? <ErrorText error={query.error} /> : <Loading />;
}

export function Muted({ children }: { children: ReactNode }) {
  return <span className={styles.muted}>{children}</span>;
}
