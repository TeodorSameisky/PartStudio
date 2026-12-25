import { useMutation } from "@tanstack/react-query";
import { useBlocker } from "@tanstack/react-router";
import {
  type FormEvent,
  type ReactNode,
  type RefObject,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { ApiError } from "@/api";
import { Button } from "./Button";
import { ConfirmDialog } from "./Dialog";
import { ErrorText } from "./Feedback";
import type { Bound } from "./Field";
import styles from "./Form.module.css";

interface FormOptions<Values, Answer> {
  initial: Values;
  /** Sends the values. "button" is the value of the button that was pressed. */
  send: (values: Values, button: string) => Promise<Answer>;
  /** Afterwards, for example to go to another page. */
  done?: (answer: Answer, button: string) => void;
}

interface Sent<Values> {
  values: Values;
  button: string;
}

export interface FormState<Values> {
  values: Values;
  /** "names" are the fields this corrects, where they are called differently. */
  set: (changes: Partial<Values>, ...names: string[]) => void;
  /** Everything a field needs: its name, its value, how to change it and what is wrong with it. */
  field: <Name extends keyof Values & string>(name: Name) => Bound<Values[Name]>;
  errorOf: (name: string) => string | undefined;
  /** What does not belong to one field. */
  error: ApiError | null;
  busy: boolean;
  dirty: boolean;
  /** What the last answer is about. */
  sent: Values | undefined;
  submit: (event: FormEvent<HTMLFormElement>) => void;
  element: RefObject<HTMLFormElement | null>;
  /** The values have been stored, so leaving the page loses nothing. */
  finished: RefObject<boolean>;
}

/**
 * The state of a form. The server checks the values, because only it knows all rules. Its
 * answer names the fields, and an error disappears as soon as somebody changes its field.
 */
export function useForm<Values extends object, Answer>({
  initial,
  send,
  done,
}: FormOptions<Values, Answer>): FormState<Values> {
  const [start] = useState(initial);
  const [values, setValues] = useState(initial);
  const [corrected, setCorrected] = useState<readonly string[]>([]);
  const element = useRef<HTMLFormElement>(null);
  const finished = useRef(false);

  const { mutate, isPending, error, variables } = useMutation<Answer, Error, Sent<Values>>({
    mutationFn: ({ values, button }) => send(values, button),
    onSuccess: (answer, { button }) => {
      finished.current = true;
      done?.(answer, button);
    },
  });

  // Whoever cannot see the page hears the first error, because its field gets the focus.
  useEffect(() => {
    if (error) element.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
  }, [error]);

  const problem = error
    ? error instanceof ApiError
      ? error
      : new ApiError({ status: 0, title: error.message })
    : null;

  const errorOf = (name: string) =>
    corrected.includes(name) ? undefined : problem?.fields[name]?.join(" ");

  const set = (changes: Partial<Values>, ...names: string[]) => {
    finished.current = false;
    setValues((current) => ({ ...current, ...changes }));
    setCorrected((current) => [...current, ...Object.keys(changes), ...names]);
  };

  const dirty = useMemo(() => !sameValues(start, values), [start, values]);

  return {
    values,
    set,
    field: (name) => ({
      name,
      value: values[name],
      onChange: (value) => set({ [name]: value } as unknown as Partial<Values>),
      error: errorOf(name),
    }),
    errorOf,
    error: problem,
    busy: isPending,
    dirty,
    sent: variables?.values,
    submit: (event) => {
      event.preventDefault();
      // A form in a dialog must not also submit the form of the page around it.
      event.stopPropagation();
      if (isPending) return;
      const submitter = (event.nativeEvent as SubmitEvent).submitter;
      setCorrected([]);
      const button = submitter instanceof HTMLButtonElement ? submitter.value : "";
      mutate({ values, button });
    },
    element,
    finished,
  };
}

function sameValues(one: object, other: object): boolean {
  return JSON.stringify(one, withFiles) === JSON.stringify(other, withFiles);
}

function withFiles(_: string, value: unknown): unknown {
  return value instanceof File ? `${value.name} ${value.size} ${value.lastModified}` : value;
}

export function Form<Values extends object>({
  form,
  label,
  guard = true,
  children,
}: {
  form: FormState<Values>;
  /** What the form is for, where the page does not say it. */
  label?: string;
  /** Asks before the page is left with unsaved text. */
  guard?: boolean;
  children: ReactNode;
}) {
  return (
    <form ref={form.element} className={styles.form} aria-label={label} onSubmit={form.submit}>
      {children}
      {guard && <LeaveGuard form={form} />}
    </form>
  );
}

/** What went wrong with the whole form, directly above its buttons. */
export function FormError({
  form,
  shown = [],
}: {
  form: FormState<object>;
  /** Names of errors that a field with another name already shows. */
  shown?: readonly string[];
}) {
  const { error, values } = form;
  if (!error) return null;
  const names = Object.keys(error.fields);
  // Fields show their own messages. Names such as "values.17" belong to the field "values".
  const others = names.filter(
    (name) => !((name.split(".")[0] ?? name) in values) && !shown.includes(name),
  );
  if (names.length > 0 && others.length === 0) return null;
  const message = others.flatMap((name) => error.fields[name] ?? []).join(" ");
  return (
    <ErrorText error={error} message={message || error.message}>
      {error.code === "outdated" && (
        <Button look="text" onClick={() => window.location.reload()}>
          Load the page again
        </Button>
      )}
    </ErrorText>
  );
}

/** Short fields beside each other. */
export function FormRow({ children }: { children: ReactNode }) {
  return <div className={styles.row}>{children}</div>;
}

export function FormGroup({ title, children }: { title: string; children: ReactNode }) {
  return (
    <fieldset className={styles.group}>
      <legend>{title}</legend>
      {children}
    </fieldset>
  );
}

function LeaveGuard<Values>({ form }: { form: FormState<Values> }) {
  const blocker = useBlocker({
    shouldBlockFn: () => form.dirty && !form.finished.current,
    enableBeforeUnload: () => form.dirty && !form.finished.current,
    withResolver: true,
  });
  return (
    <ConfirmDialog
      open={blocker.status === "blocked"}
      title="Leave without saving?"
      text="What you entered on this page will be lost."
      button="Leave"
      cancel="Stay"
      onCancel={() => blocker.reset?.()}
      onConfirm={() => blocker.proceed?.()}
    />
  );
}
