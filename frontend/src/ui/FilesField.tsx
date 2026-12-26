import { Upload, X } from "lucide-react";
import { useId, useRef } from "react";
import { count, formatSize } from "@/format";
import { Button, IconButton } from "./Button";
import { classes } from "./classes";
import { useDrop } from "./drop";
import type { Bound } from "./Field";
import field from "./Field.module.css";
import styles from "./FilesField.module.css";

interface FilesFieldProps extends Bound<File[]> {
  label: string;
  hint?: string;
  accept?: string;
}

/** Several files that are sent together with a form. They can be dropped or chosen. */
export function FilesField({ label, hint, accept, error, value, onChange }: FilesFieldProps) {
  const id = useId();
  const chooser = useRef<HTMLInputElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const add = (files: readonly File[]) => {
    // A corrected file has the same name and replaces the first one.
    const all = new Map([...value, ...files].map((file) => [file.name, file]));
    if (files.length > 0) onChange([...all.values()]);
  };
  const { above, target } = useDrop(add);
  return (
    <fieldset aria-describedby={hint ? `${id}-hint` : undefined}>
      <legend className={field.label}>{label}</legend>
      {hint && (
        <p id={`${id}-hint`} className={field.hint}>
          {hint}
        </p>
      )}
      <div {...target} className={classes(styles.area, above && styles.above)}>
        <Button ref={button} onClick={() => chooser.current?.click()}>
          <Upload size={16} aria-hidden />
          {value.length > 0 ? "Add files" : "Choose files"}
        </Button>
        <span className={styles.note}>or drop them here</span>
        <input
          ref={chooser}
          type="file"
          hidden
          multiple
          accept={accept}
          onChange={({ target }) => {
            add([...(target.files ?? [])]);
            target.value = ""; // so that the same file can be chosen again
          }}
        />
        {value.length > 0 && (
          <ul className={styles.files} aria-label={count(value.length, "file")}>
            {value.map((file) => (
              <li key={file.name}>
                <span>{file.name}</span>
                <span className={styles.note}>{formatSize(file.size)}</span>
                <IconButton
                  icon={X}
                  label={`Remove ${file.name}`}
                  hint="Remove"
                  onClick={() => {
                    onChange(value.filter((one) => one !== file));
                    button.current?.focus(); // the button that had the focus is gone
                  }}
                />
              </li>
            ))}
          </ul>
        )}
      </div>
      {error && <p className={field.error}>{error}</p>}
    </fieldset>
  );
}
