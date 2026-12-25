import type { ReactNode } from "react";
import { classes } from "./classes";
import styles from "./Status.module.css";
import type { Tone } from "./tone";

/** A coloured dot beside a word. The word alone says it too. */
export function Status({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span className={classes(styles.status, tone !== "none" && styles[tone])}>
      <span className={styles.dot} aria-hidden />
      <span>{children}</span>
    </span>
  );
}
