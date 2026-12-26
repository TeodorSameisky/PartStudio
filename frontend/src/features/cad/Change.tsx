/** What a change of the CAD data brings, before somebody approves it and afterwards. */
import { Link } from "@tanstack/react-router";
import { Pencil, Upload, X } from "lucide-react";
import {
  api,
  asForm,
  asUpload,
  type CadChange,
  type CadContent,
  type ChangedItem,
  type ItemVersionInfo,
  type PartName,
  read,
} from "@/api";
import { count, listed } from "@/format";
import { itemKinds } from "@/labels";
import { ActionDialog } from "@/ui/ActionDialog";
import { Actions, Button, IconButton } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { Muted } from "@/ui/Feedback";
import { TextArea } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";
import { Fact, Facts, Section } from "@/ui/Page";
import { Status } from "@/ui/Status";
import styles from "./Cad.module.css";
import { Convention } from "./Convention";
import { DrawingGroup } from "./Drawing";
import { EditCad } from "./EditCad";
import { Findings } from "./Findings";
import { ContentTiles, DrawingTile, ModelTile, Tiles } from "./Tiles";
import { UploadArea } from "./Upload";

export function Change({ change }: { change: CadChange }) {
  const { part, content } = change;
  return part && content ? (
    <OfPart change={change} part={part} content={content} />
  ) : (
    <OfLibrary change={change} />
  );
}

/** Errors and notes, with the names of what does not fit if there are several of them. */
function found({ pairs, content }: CadChange, which: "errors" | "notes"): string[] {
  if (pairs.length === 0) return content?.[which] ?? [];
  return pairs.flatMap((pair) =>
    pair[which].map((text) => (pairs.length > 1 ? `${pair.name}: ${text}` : text)),
  );
}

// --- A part ------------------------------------------------------------------

function OfPart({
  change,
  part,
  content,
}: {
  change: CadChange;
  part: PartName;
  content: CadContent;
}) {
  const { before, change_reason, items } = change;
  const value = content.value || change.automatic_value;
  const old = before && (before.value || change.automatic_value);
  const tiles = (
    <>
      <ContentTiles
        content={content}
        about={(item) => (
          <>
            <Origin item={item} items={items} />
            {items.some(({ now }) => now.id === item.id) && <Convention item={item} />}
          </>
        )}
      />
      <Findings errors={found(change, "errors")} notes={found(change, "notes")} />
      <Facts>
        <Fact name="Value">
          {value}
          {old && old !== value && <Muted> instead of {old}</Muted>}
        </Fact>
      </Facts>
    </>
  );
  const title = "CAD data";
  return (
    <>
      {change_reason && (
        <Section title="Why">
          <p>{change_reason}</p>
        </Section>
      )}
      {change.can_edit ? (
        <EditCad
          title={title}
          kpn={part.kpn}
          draft={{
            version: change.version,
            content,
            change_reason: change.needs_reason ? change_reason : null,
          }}
          automatic={change.automatic_value}
        >
          {tiles}
        </EditCad>
      ) : (
        <Section title={title}>{tiles}</Section>
      )}
      {before && (
        <Section title="Before">
          <ContentTiles content={before} />
        </Section>
      )}
    </>
  );
}

/** Whether it is new, and for how many parts it changes something. */
function Origin({ item, items }: { item: ItemVersionInfo; items: ChangedItem[] }) {
  const changed = items.find(({ now }) => now.id === item.id);
  if (!changed) {
    return (
      <span className={styles.status}>
        {item.approved ? (
          <Status tone="good">In the library</Status>
        ) : (
          <Status tone="bad">Not approved</Status>
        )}
      </span>
    );
  }
  const { before, differences, parts } = changed;
  return (
    <div className={styles.status}>
      <Status tone="wait">{before ? `New version ${item.number}` : "New"}</Status>
      {parts > 0 && (
        <Link to="/library/$id" params={{ id: item.item }}>
          {count(parts, "part uses", "parts use")} it
        </Link>
      )}
      {differences.length > 0 && (
        <ul className={styles.differences}>
          {differences.map((text) => (
            <li key={text}>{text}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

// --- The library -------------------------------------------------------------

function OfLibrary({ change }: { change: CadChange }) {
  const { id, version, can_edit, items } = change;
  const send = (files: File[], answers: object) =>
    read(
      api.POST("/api/v1/cad-changes/{change_id}/files", {
        params: { path: { change_id: id } },
        body: { version, ...answers, files: files.map(asUpload) },
        bodySerializer: asForm,
      }),
    );
  const numbers = (["symbol", "footprint"] as const).map((kind) => {
    const number = items.filter(({ now }) => now.kind === kind).length;
    return number > 0 ? count(number, kind) : "";
  });
  const content = (upload?: () => void) => (
    <Section
      title={listed(numbers.filter(Boolean)) || "No files yet"}
      tools={
        upload && (
          <>
            <IconButton icon={Upload} label="Upload more files" onClick={upload} />
            <Rename change={change} />
          </>
        )
      }
    >
      <Findings errors={found(change, "errors")} notes={found(change, "notes")} />
      <ul className={styles.items}>
        {items.map((item, index) => (
          <li key={item.now.id}>
            <Changed item={item} items={items} removable={can_edit} lazy={index > 1} />
          </li>
        ))}
      </ul>
    </Section>
  );
  return can_edit ? <UploadArea send={send}>{content}</UploadArea> : content();
}

function Changed({
  item,
  items,
  removable,
  lazy,
}: {
  item: ChangedItem;
  items: ChangedItem[];
  removable: boolean;
  lazy: boolean;
}) {
  const { now, before } = item;
  const old = before?.footprint?.model;
  return (
    <DrawingGroup items={[now, before]}>
      <Tiles pairs>
        <DrawingTile
          title={itemKinds[now.kind]}
          item={now}
          lazy={lazy}
          tools={removable && <Remove item={now} />}
        >
          <Origin item={now} items={items} />
          <Convention item={now} lazy={lazy} />
        </DrawingTile>
        {before && (
          <DrawingTile title={`Before: version ${before.number}`} item={before} lazy={lazy} />
        )}
        {now.footprint && <ModelTile item={now} />}
        {old && old.view !== now.footprint?.model?.view && (
          <ModelTile title="3D model before" item={before} />
        )}
      </Tiles>
    </DrawingGroup>
  );
}

function Remove({ item }: { item: ItemVersionInfo }) {
  return (
    <ActionDialog
      trigger={<IconButton icon={X} label={`Remove ${item.name}`} hint="Remove" />}
      title={`Remove ${item.name}?`}
      text="It is removed from this change only."
      button="Remove"
      bad
      reason={false}
      send={() =>
        read(
          api.DELETE("/api/v1/cad-versions/{version_id}", {
            params: { path: { version_id: item.id } },
          }),
        )
      }
    />
  );
}

function Rename({ change }: { change: CadChange }) {
  return (
    <Dialog trigger={<IconButton icon={Pencil} label="Change the text" />} title="What is new">
      {(close) => <RenameForm change={change} close={close} />}
    </Dialog>
  );
}

function RenameForm({ change, close }: { change: CadChange; close: () => void }) {
  const { id, version, change_reason } = change;
  const form = useForm({
    initial: { change_reason },
    send: (values) =>
      read(
        api.PUT("/api/v1/cad-changes/{change_id}", {
          params: { path: { change_id: id } },
          body: { ...values, version },
        }),
      ),
    done: close,
  });
  return (
    <Form form={form} guard={false}>
      <TextArea {...form.field("change_reason")} label="What is new" rows={2} autoFocus />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          Save
        </Button>
        <Button onClick={close}>Cancel</Button>
      </Actions>
    </Form>
  );
}
