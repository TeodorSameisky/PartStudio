import { type ComponentProps, useState } from "react";
import styles from "./Bars.module.css";
import { Hint } from "./Button";
import { classes } from "./classes";

export interface Bar {
  key: string;
  value: number;
  /** What it stands for, such as "24 Dec 2026: 132 used". */
  text: string;
}

const HEIGHT = 24;
const GAP = 2;

/**
 * A button with small bars that show how something went until now. Pointing at a bar says what it
 * stands for. Not everybody can point, so the button has to lead to all values.
 */
export function Bars({
  label,
  bars,
  limit,
  ...rest
}: Omit<ComponentProps<"button">, "children"> & {
  /** Where the button leads, for screen readers. */
  label: string;
  /** The present time comes last. */
  bars: readonly Bar[];
  /** A line that the bars are measured against. */
  limit?: number | null;
}) {
  const present = bars.length - 1;
  const [pointed, setPointed] = useState(present);
  const step = Math.floor(150 / bars.length);
  const width = step * bars.length - GAP;
  const highest = Math.max(1, limit ?? 0, ...bars.map((bar) => bar.value));
  const heightOf = (value: number) => (value / highest) * HEIGHT;
  return (
    <Hint text={bars[pointed]?.text ?? ""} follow>
      <button type="button" {...rest} className={styles.bars} aria-label={label}>
        <svg width={width} height={HEIGHT} aria-hidden>
          {bars.map(({ key, value }, index) => {
            const height = value > 0 ? Math.max(1, heightOf(value)) : 0;
            return (
              <g
                key={key}
                className={classes(
                  index === present && styles.present,
                  index === pointed && styles.pointed,
                )}
                onPointerEnter={() => setPointed(index)}
              >
                <rect className={styles.column} x={index * step} width={step} height={HEIGHT} />
                <rect
                  className={styles.bar}
                  x={index * step}
                  y={HEIGHT - height}
                  width={step - GAP}
                  height={height}
                />
              </g>
            );
          })}
          {limit && (
            <line
              className={styles.limit}
              x2={width}
              y1={HEIGHT - heightOf(limit) + 0.5}
              y2={HEIGHT - heightOf(limit) + 0.5}
            />
          )}
        </svg>
      </button>
    </Hint>
  );
}
