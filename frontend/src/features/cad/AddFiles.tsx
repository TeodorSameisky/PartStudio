import { useNavigate } from "@tanstack/react-router";
import { Plus, Upload } from "lucide-react";
import { api, asForm, asUpload, type CadChange, read, type SameName } from "@/api";
import { Actions, Button, IconButton } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { TextArea } from "@/ui/Field";
import { FilesField } from "@/ui/FilesField";
import { Form, FormError, type FormState, useForm } from "@/ui/Form";
import styles from "./Cad.module.css";
import { CAD_FILES } from "./Upload";

/** Brings many symbols and footprints into the library at once. */
export function AddToLibrary() {
  return (
    <Dialog
      trigger={<IconButton icon={Plus} label="Add symbols and footprints" />}
      title="Add symbols and footprints"
      text="They are for parts that come later, or new versions of what is there. Files for a single part are uploaded on its page."
    >
      {(close) => (
        <FilesForm
          hint="Symbols, footprints and their 3D models as STEP files"
          send={(values, same_name) =>
            read(
              api.POST("/api/v1/cad-changes", {
                body: { ...values, files: values.files.map(asUpload), same_name },
                bodySerializer: asForm,
              }),
            )
          }
          close={close}
        />
      )}
    </Dialog>
  );
}

/** Another version of one symbol or footprint. */
export function NewVersion({ id, name, hint }: { id: string; name: string; hint: string }) {
  return (
    <Dialog
      trigger={<IconButton icon={Upload} label="Upload a new version" />}
      title={`New version of ${name}`}
      text="After its approval it is valid for all parts that use it."
    >
      {(close) => (
        <FilesForm
          hint={hint}
          send={(values) =>
            read(
              api.POST("/api/v1/library/{item_id}/versions", {
                params: { path: { item_id: id } },
                body: { ...values, files: values.files.map(asUpload) },
                bodySerializer: asForm,
              }),
            )
          }
          close={close}
        />
      )}
    </Dialog>
  );
}

interface Values {
  files: File[];
  change_reason: string;
}

/** The files and what is new. Afterwards the change is prepared on the page of its review. */
function FilesForm({
  hint,
  send,
  close,
}: {
  hint: string;
  send: (values: Values, same_name: SameName) => Promise<CadChange>;
  close: () => void;
}) {
  const navigate = useNavigate();
  const form = useForm<Values, CadChange>({
    initial: { files: [], change_reason: "" },
    send: async (values, button) => {
      if (values.files.length === 0) throw new Error("Choose the files first.");
      return send(values, (button || "ask") as SameName);
    },
    done: ({ id }) => navigate({ to: "/reviews/$kind/$id", params: { kind: "cad_revision", id } }),
  });
  return (
    <Form form={form} guard={false}>
      <FilesField {...form.field("files")} label="Files" hint={hint} accept={CAD_FILES} />
      <TextArea {...form.field("change_reason")} label="What is new" rows={2} />
      {asked(form) ? (
        <SameNames form={form} />
      ) : (
        <>
          <FormError form={form} />
          <Actions>
            <Button type="submit" look="main" busy={form.busy}>
              Upload
            </Button>
            <Button onClick={close}>Cancel</Button>
          </Actions>
        </>
      )}
    </Form>
  );
}

/** The question is about the files that were sent, so other files take it away. */
function asked({ error, sent, values }: FormState<Values>): boolean {
  return error?.code === "needs_confirmation" && sent?.files === values.files;
}

function SameNames({ form }: { form: FormState<Values> }) {
  return (
    <div role="alert" className={styles.question}>
      {form.error?.doubts.map((doubt) => (
        <p key={doubt}>{doubt}</p>
      ))}
      <Actions>
        <Button type="submit" value={"new_version" satisfies SameName} look="main" busy={form.busy}>
          New version for all parts
        </Button>
        <Button type="submit" value={"keep" satisfies SameName} busy={form.busy}>
          Keep what the library has
        </Button>
      </Actions>
    </div>
  );
}
