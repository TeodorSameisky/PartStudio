import { classes } from "./classes";
import styles from "./Narrow.module.css";

interface Choice<Value extends string> {
  value: Value;
  text: string;
  number: number;
}

/** Shows only some of the rows below, with the number of rows behind every choice. */
export function Narrow<Value extends string>({
  label,
  all,
  value,
  choices,
  onChange,
}: {
  label: string;
  /** How many rows there are without a choice. */
  all: number;
  value: Value | undefined;
  choices: readonly Choice<Value>[];
  onChange: (value: Value | undefined) => void;
}) {
  const shown: { value: Value | undefined; text: string; number: number }[] = [
    { value: undefined, text: "All", number: all },
    ...choices,
  ];
  return (
    <fieldset className={styles.choices} aria-label={label}>
      {shown.map((one) => (
        <button
          key={one.value ?? ""}
          type="button"
          aria-pressed={one.value === value}
          className={classes(styles.choice, one.value === value && styles.chosen)}
          onClick={() => onChange(one.value)}
        >
          {one.text} <span>{one.number}</span>
        </button>
      ))}
    </fieldset>
  );
}
