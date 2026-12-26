/** Symbols, footprints and 3D models that are uploaded as soon as somebody drops them. */
import { useMutation } from "@tanstack/react-query";
import { type ReactNode, useRef, useState } from "react";
import { ApiError, type SameName } from "@/api";
import { Actions, Button } from "@/ui/Button";
import { classes } from "@/ui/classes";
import { Dialog } from "@/ui/Dialog";
import { useDrop } from "@/ui/drop";
import { ErrorText, Loading } from "@/ui/Feedback";
import { SelectField } from "@/ui/Field";
import styles from "./Cad.module.css";

/** What the files can be, for the window that chooses them. */
export const CAD_FILES = ".kicad_sym,.kicad_mod,.step,.stp";

/** What somebody has said about the files, after the server had a question. */
export interface Answers {
  symbol?: string;
  same_name?: SameName;
}

interface Sent {
  files: File[];
  answers: Answers;
}

/** An area that takes files. Its content can also open the window to choose them. */
export function UploadArea<Answer>({
  send,
  done,
  children,
}: {
  send: (files: File[], answers: Answers) => Promise<Answer>;
  done?: (answer: Answer) => void;
  children: (choose: () => void) => ReactNode;
}) {
  const chooser = useRef<HTMLInputElement>(null);
  const { mutate, reset, isPending, error, variables } = useMutation<Answer, Error, Sent>({
    mutationFn: ({ files, answers }) => send(files, answers),
    onSuccess: done,
  });
  const take = (files: File[]) => {
    if (files.length > 0 && !isPending) mutate({ files, answers: {} });
  };
  const { above, target } = useDrop(take);
  const question = error instanceof ApiError && error.code === "needs_confirmation" ? error : null;

  return (
    <div {...target} className={classes(styles.area, above && styles.above)}>
      {children(() => chooser.current?.click())}
      <input
        ref={chooser}
        type="file"
        hidden
        multiple
        accept={CAD_FILES}
        onChange={({ target }) => {
          take([...(target.files ?? [])]);
          target.value = ""; // so that the same file can be chosen again
        }}
      />
      {isPending && <Loading>Reading the files…</Loading>}
      {!question && <ErrorText error={error} />}
      {question && variables && (
        <Question
          about={question}
          close={reset}
          answer={(more) =>
            mutate({ files: variables.files, answers: { ...variables.answers, ...more } })
          }
        />
      )}
    </div>
  );
}

function Question({
  about,
  answer,
  close,
}: {
  about: ApiError;
  answer: (more: Answers) => void;
  close: () => void;
}) {
  const { choices, doubts } = about;
  if (choices.length > 0) {
    return (
      <Dialog open onClose={close} title="Which symbol is it?" text="The file has several.">
        <Choice names={choices} choose={(symbol) => answer({ symbol })} close={close} />
      </Dialog>
    );
  }
  return (
    <Dialog open onClose={close} title="The library has something else with this name">
      <div className={styles.question}>
        {doubts.map((doubt) => (
          <p key={doubt}>{doubt}</p>
        ))}
        <SameNameButtons answer={(same_name) => answer({ same_name })} />
      </div>
    </Dialog>
  );
}

/** What to do with a file if the library has something else with its name. */
export function SameNameButtons({ answer }: { answer: (same_name: SameName) => void }) {
  return (
    <Actions>
      <Button look="main" onClick={() => answer("keep")}>
        Keep what the library has
      </Button>
      <Button onClick={() => answer("new_version")}>New version for all parts</Button>
    </Actions>
  );
}

function Choice({
  names,
  choose,
  close,
}: {
  names: string[];
  choose: (name: string) => void;
  close: () => void;
}) {
  const [name, setName] = useState("");
  return (
    <form
      className={styles.question}
      onSubmit={(event) => {
        event.preventDefault();
        choose(name);
      }}
    >
      <SelectField
        name="symbol"
        label="Symbol"
        prompt="Choose a symbol"
        value={name}
        onChange={setName}
        options={names.map((one) => [one, one])}
      />
      <Actions>
        <Button type="submit" look="main">
          Use it
        </Button>
        <Button onClick={close}>Cancel</Button>
      </Actions>
    </form>
  );
}
