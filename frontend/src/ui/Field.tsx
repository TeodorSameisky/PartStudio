import { useRouter } from "@tanstack/react-router";
import { Search } from "lucide-react";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import { classes } from "./classes";
import styles from "./Field.module.css";

/** What every field gets from the form it belongs to. */
export interface Bound<Value> {
  name: string;
  value: Value;
  onChange: (value: Value) => void;
  error?: string | undefined;
}

interface Described {
  label: string;
  hint?: ReactNode;
  optional?: boolean;
}

interface FrameProps extends Described {
  error?: string | undefined;
  /** Icons on the right of the label. */
  tools?: ReactNode;
  children: (props: {
    id: string;
    className: string | undefined;
    required: boolean;
    "aria-invalid": boolean;
    "aria-describedby": string | undefined;
  }) => ReactNode;
}

/** Label, hint and error around an input, and the connections between them. */
export function FieldFrame({ label, hint, error, tools, optional = false, children }: FrameProps) {
  const id = useId();
  const described = classes(hint ? `${id}-hint` : "", error && `${id}-error`);
  const name = (
    <label htmlFor={id} className={styles.label}>
      {label}
      {optional && <span className={styles.optional}> (optional)</span>}
    </label>
  );
  return (
    <div className={styles.field}>
      {tools ? (
        <div className={styles.head}>
          {name}
          {tools}
        </div>
      ) : (
        name
      )}
      {hint && (
        <p id={`${id}-hint`} className={styles.hint}>
          {hint}
        </p>
      )}
      {children({
        id,
        className: styles.input,
        required: !optional,
        "aria-invalid": Boolean(error),
        "aria-describedby": described || undefined,
      })}
      {error && (
        <p id={`${id}-error`} className={styles.error}>
          {error}
        </p>
      )}
    </div>
  );
}

interface TextFieldProps extends Described, Bound<string> {
  type?: "text" | "url" | "date" | "search";
  /** Numbers get the fitting keyboard, but the server decides what is a number. */
  numeric?: boolean;
  short?: boolean;
  placeholder?: string;
  maxLength?: number;
  autoFocus?: boolean;
  suggestions?: readonly string[];
}

export function TextField({
  label,
  hint,
  optional,
  error,
  value,
  onChange,
  numeric = false,
  short = false,
  suggestions,
  type = "text",
  ...rest
}: TextFieldProps) {
  const list = useId();
  return (
    <FieldFrame label={label} hint={hint} optional={optional ?? false} error={error}>
      {({ className, ...frame }) => (
        <>
          <input
            {...frame}
            {...rest}
            type={type}
            className={classes(className, numeric && styles.numeric, short && styles.short)}
            inputMode={numeric ? "decimal" : undefined}
            autoComplete="off"
            value={value}
            list={suggestions ? list : undefined}
            onChange={(event) => onChange(event.target.value)}
          />
          {suggestions && (
            <datalist id={list}>
              {suggestions.map((name) => (
                <option key={name} value={name} />
              ))}
            </datalist>
          )}
        </>
      )}
    </FieldFrame>
  );
}

/** The password of the person who is signed in, before something that needs more than a session. */
export function PasswordField({
  label,
  error,
  username,
  value,
  onChange,
  ...rest
}: Bound<string> & { label: string; username: string; autoFocus?: boolean }) {
  return (
    <>
      {/* Without it, password managers take the text field before the password for the username. */}
      <input type="text" name="username" autoComplete="username" value={username} readOnly hidden />
      <FieldFrame label={label} error={error}>
        {(frame) => (
          <input
            {...frame}
            {...rest}
            type="password"
            autoComplete="current-password"
            value={value}
            onChange={(event) => onChange(event.target.value)}
          />
        )}
      </FieldFrame>
    </>
  );
}

interface TextAreaProps extends Described, Bound<string> {
  rows?: number;
  autoFocus?: boolean;
  placeholder?: string;
  tools?: ReactNode;
}

export function TextArea({
  label,
  hint,
  optional,
  error,
  tools,
  value,
  onChange,
  rows = 3,
  ...rest
}: TextAreaProps) {
  return (
    <FieldFrame label={label} hint={hint} optional={optional ?? false} error={error} tools={tools}>
      {(frame) => (
        <textarea
          {...frame}
          {...rest}
          rows={rows}
          value={value}
          onChange={(event) => onChange(event.target.value)}
        />
      )}
    </FieldFrame>
  );
}

export type Option<Value extends string> = readonly [Value, string];

/** The entries of a label map as choices. */
export function optionsOf<Value extends string>(labels: Record<Value, string>): Option<Value>[] {
  return Object.entries(labels) as [Value, string][];
}

export function SelectField<Value extends string>({
  label,
  hint,
  optional,
  error,
  value,
  onChange,
  options,
  prompt,
  short = false,
  ...rest
}: Described &
  Bound<Value> & {
    options: readonly Option<Value>[];
    /** Stands there as long as nothing is chosen, for example "Choose a category". */
    prompt?: string;
    short?: boolean;
  }) {
  return (
    <FieldFrame label={label} hint={hint} optional={optional ?? false} error={error}>
      {({ className, required, ...frame }) => (
        <select
          {...frame}
          {...rest}
          // Browsers refuse a required list with an empty value. Without a prompt, an empty
          // value is an answer like every other.
          required={required && prompt !== undefined}
          className={classes(className, short && styles.short)}
          value={value}
          onChange={(event) => onChange(event.target.value as Value)}
        >
          {prompt !== undefined && (!required || !value) && <option value="">{prompt}</option>}
          {options.map(([key, text]) => (
            <option key={key} value={key}>
              {text}
            </option>
          ))}
        </select>
      )}
    </FieldFrame>
  );
}

/** Check fields beside each other that belong together. */
export function CheckRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <fieldset className={styles.checks} aria-label={label}>
      {children}
    </fieldset>
  );
}

export function CheckField({
  label,
  hint,
  error,
  value,
  onChange,
  name,
  disabled,
}: Omit<Described, "optional"> & Bound<boolean> & { disabled?: boolean }) {
  const id = useId();
  return (
    <div className={styles.check}>
      <input
        type="checkbox"
        id={id}
        name={name}
        checked={value}
        disabled={disabled}
        aria-describedby={hint ? `${id}-hint` : undefined}
        onChange={(event) => onChange(event.target.checked)}
      />
      <label htmlFor={id}>{label}</label>
      {hint && (
        <p id={`${id}-hint`} className={styles.hint}>
          {hint}
        </p>
      )}
      {error && <p className={styles.error}>{error}</p>}
    </div>
  );
}

/** A few choices that exclude each other, all visible. */
export function ChoiceField<Value extends string>({
  label,
  hint,
  error,
  name,
  value,
  onChange,
  options,
}: Described & Bound<Value> & { options: readonly Option<Value>[] }) {
  const id = useId();
  return (
    <fieldset aria-describedby={hint ? `${id}-hint` : undefined}>
      <legend className={styles.label}>{label}</legend>
      {hint && (
        <p id={`${id}-hint`} className={styles.hint}>
          {hint}
        </p>
      )}
      <div className={styles.choices}>
        {options.map(([key, text]) => (
          <div key={key} className={styles.check}>
            <input
              type="radio"
              id={`${id}-${key}`}
              name={name}
              checked={value === key}
              onChange={() => onChange(key)}
            />
            <label htmlFor={`${id}-${key}`}>{text}</label>
          </div>
        ))}
      </div>
      {error && <p className={styles.error}>{error}</p>}
    </fieldset>
  );
}

export function FileField({
  label,
  hint,
  optional,
  error,
  name,
  onChange,
  accept,
}: Described & Omit<Bound<File | null>, "value"> & { accept?: string }) {
  return (
    <FieldFrame label={label} hint={hint} optional={optional ?? false} error={error}>
      {({ className: _, ...frame }) => (
        <input
          {...frame}
          type="file"
          name={name}
          accept={accept}
          className={styles.file}
          onChange={(event) => onChange(event.target.files?.[0] ?? null)}
        />
      )}
    </FieldFrame>
  );
}

/** Text that is passed on after a short pause, so that not every letter is a request. */
function usePause(value: string, onChange: (value: string) => void) {
  const [text, setText] = useState(value);
  const sent = useRef(value);
  const change = useRef(onChange);
  change.current = onChange;
  // The panel in KiCad has none.
  const router: ReturnType<typeof useRouter> | null = useRouter({ warn: false });

  // The address can change without typing, for example with the back button.
  useEffect(() => {
    if (value !== sent.current) {
      sent.current = value;
      setText(value);
    }
  }, [value]);

  useEffect(() => {
    if (text === sent.current) return;
    const timer = setTimeout(() => {
      // Whoever has already chosen a link must not be brought back to the list.
      const { location, resolvedLocation } = router?.state ?? {};
      if (resolvedLocation && location?.pathname !== resolvedLocation.pathname) return;
      sent.current = text;
      change.current(text);
    }, 250);
    return () => clearTimeout(timer);
  }, [text, router]);

  return [text, setText] as const;
}

interface FilterProps {
  label: string;
  value: string;
  onChange: (value: string) => void;
}

/** Narrows a list while typing. */
export function SearchField({
  label,
  value,
  onChange,
  onEnter,
  autoFocus = false,
}: FilterProps & { onEnter?: (text: string) => void; autoFocus?: boolean }) {
  const [text, setText] = usePause(value, onChange);
  return (
    <div className={styles.search}>
      <Search size={14} aria-hidden />
      <input
        type="search"
        className={styles.input}
        aria-label={label}
        placeholder={label}
        spellCheck={false}
        autoComplete="off"
        // biome-ignore lint/a11y/noAutofocus: only on pages that people open to search
        autoFocus={autoFocus}
        value={text}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => event.key === "Enter" && text.trim() && onEnter?.(text.trim())}
      />
    </div>
  );
}

/** A small field that narrows a list by one property. */
export function FilterText({
  label,
  value,
  onChange,
  type = "text",
  placeholder,
}: FilterProps & { type?: "text" | "date"; placeholder?: string }) {
  const [text, setText] = usePause(value, onChange);
  const id = useId();
  return (
    <div className={styles.filter}>
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        type={type}
        className={styles.input}
        placeholder={placeholder}
        spellCheck={false}
        autoComplete="off"
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
    </div>
  );
}

/** The same with fixed choices. The first one is no limit. */
export function FilterSelect<Value extends string>({
  label,
  any,
  value,
  onChange,
  options,
  plain = false,
}: {
  label: string;
  /** The words for no limit, such as "Any status". */
  any: string;
  value: Value | undefined;
  onChange: (value: Value | undefined) => void;
  options: readonly Option<Value>[];
  /** Without a visible label, where "any" already says what it is about. */
  plain?: boolean;
}) {
  const id = useId();
  return (
    <div className={styles.filter}>
      <label htmlFor={id} className={plain ? "visually-hidden" : undefined}>
        {label}
      </label>
      <select
        id={id}
        className={styles.input}
        value={value ?? ""}
        onChange={(event) => onChange((event.target.value || undefined) as Value | undefined)}
      >
        <option value="">{any}</option>
        {options.map(([key, text]) => (
          <option key={key} value={key}>
            {text}
          </option>
        ))}
      </select>
    </div>
  );
}

/** Search and filters above a list. */
export function Filters({ children }: { children: ReactNode }) {
  return (
    <search className={styles.filters} aria-label="Filters">
      {children}
    </search>
  );
}
