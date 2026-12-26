import { Pencil, Upload } from "lucide-react";
import type { ReactElement, ReactNode } from "react";
import { api, asForm, asUpload, type PartCad, read } from "@/api";
import { Button, IconButton } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { Muted } from "@/ui/Feedback";
import { Section } from "@/ui/Page";
import styles from "./Cad.module.css";
import { ChooseForm, type Draft } from "./ChooseForm";
import { type Answers, UploadArea } from "./Upload";

/** The CAD data of a part where somebody can change it: with files, or from the library. */
export function EditCad({
  title,
  note,
  kpn,
  draft,
  automatic,
  done,
  children,
}: {
  title: string;
  note?: ReactNode;
  kpn: string;
  draft: Draft;
  /** The value that a schematic shows if nobody enters one. */
  automatic: string;
  done?: (cad: PartCad) => void;
  /** What is there now. Without anything, this is the place for the first files. */
  children?: ReactNode;
}) {
  const send = (files: File[], answers: Answers) =>
    read(
      api.POST("/api/v1/parts/{kpn}/cad/files", {
        params: { path: { kpn } },
        body: { version: draft.version, ...answers, files: files.map(asUpload) },
        bodySerializer: asForm,
      }),
    );
  const choose = (trigger: ReactElement) => (
    <Dialog trigger={trigger} title={`${title} of ${kpn}`}>
      {(close) => (
        <ChooseForm kpn={kpn} draft={draft} automatic={automatic} done={done} close={close} />
      )}
    </Dialog>
  );
  return (
    <UploadArea send={send} done={done}>
      {(open) => (
        <Section
          title={title}
          note={note}
          tools={
            children && (
              <>
                <IconButton icon={Upload} label="Upload other files" onClick={open} />
                {choose(<IconButton icon={Pencil} label="Edit" />)}
              </>
            )
          }
        >
          {children ?? (
            <div className={styles.empty}>
              <Button onClick={open}>
                <Upload size={16} aria-hidden />
                Upload files
              </Button>
              {choose(<Button look="quiet">Choose from the library</Button>)}
              <Muted>Drop the symbol, the footprint and the 3D model here.</Muted>
            </div>
          )}
        </Section>
      )}
    </UploadArea>
  );
}
