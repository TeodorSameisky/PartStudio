import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import {
  ApiError,
  api,
  type CadContent,
  type ItemKind,
  type LibraryRow,
  type PageLibraryRow,
  type PartCad,
  read,
} from "@/api";
import { Sub } from "@/features/shared/Names";
import { formatNumber } from "@/format";
import { itemKinds } from "@/labels";
import { Actions, Button } from "@/ui/Button";
import type { Bound } from "@/ui/Field";
import { TextArea, TextField } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";
import { Suggest } from "@/ui/Suggest";
import styles from "./Cad.module.css";
import { drawingOf } from "./Drawing";
import { cadQueries } from "./queries";

interface Named {
  id: string;
  name: string;
}

export interface Draft {
  /** The version of the draft. Without one, saving begins a new draft. */
  version: number | null;
  content: CadContent | null;
  /** Nothing, if there is nothing to explain: the part gets its first CAD data. */
  change_reason: string | null;
}

/** Symbol and footprint from the library, and the value that the schematic shows. */
export function ChooseForm({
  kpn,
  draft,
  automatic,
  done,
  close,
}: {
  kpn: string;
  draft: Draft;
  /** The value that stands there if nobody enters one. */
  automatic: string;
  done?: (cad: PartCad) => void;
  close: () => void;
}) {
  const { content, version } = draft;
  const [picked, setPicked] = useState({
    symbol: namedOf(content?.symbol),
    footprint: namedOf(content?.footprint),
  });
  const form = useForm({
    initial: {
      symbol: content?.symbol?.name ?? "",
      footprint: content?.footprint?.name ?? "",
      value: content?.value ?? "",
      change_reason: draft.change_reason ?? "",
    },
    send: async ({ symbol, footprint, value, change_reason }) => {
      const body = {
        version,
        symbol: await idOf(symbol, picked.symbol, "symbol"),
        footprint: await idOf(footprint, picked.footprint, "footprint"),
        value,
        change_reason,
      };
      return read(api.PUT("/api/v1/parts/{kpn}/cad", { params: { path: { kpn } }, body }));
    },
    done: (cad) => {
      close();
      done?.(cad);
    },
  });
  const field = (kind: ItemKind) => (
    <LibraryField
      {...form.field(kind)}
      kind={kind}
      onPick={(item) => setPicked((before) => ({ ...before, [kind]: item }))}
    />
  );
  return (
    <Form form={form} guard={false}>
      {field("symbol")}
      {field("footprint")}
      <TextField
        {...form.field("value")}
        label="Value"
        hint="Stands beside the symbol in the schematic."
        placeholder={automatic}
        optional
      />
      {draft.change_reason !== null && (
        <TextArea {...form.field("change_reason")} label="What is new" rows={2} />
      )}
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

function namedOf(item: (Named & { item: string }) | null | undefined): Named | undefined {
  return item ? { id: item.item, name: item.name } : undefined;
}

/** Names are unique, so one that was typed is as good as one that was picked. */
async function idOf(
  text: string,
  picked: Named | undefined,
  kind: ItemKind,
): Promise<string | null> {
  const name = text.trim();
  if (!name) return null;
  if (picked?.name === name) return picked.id;
  const query = { kind, q: name };
  const { items } = await read(api.GET("/api/v1/library", { params: { query } }));
  const [first] = items; // the name itself comes first
  if (first?.name.toLowerCase() === name.toLowerCase()) return first.id;
  const fields = { [kind]: [`The library has no ${itemKinds[kind].toLowerCase()} ${name}.`] };
  throw new ApiError({ status: 422, title: "Please check the fields.", fields });
}

function LibraryField({
  kind,
  onPick,
  ...field
}: Bound<string> & { kind: ItemKind; onPick: (item: LibraryRow) => void }) {
  const [typed, setTyped] = useState("");
  const { data } = useQuery(cadQueries.library({ kind, q: typed }));
  return (
    <Suggest
      {...field}
      label={itemKinds[kind]}
      optional
      onSearch={setTyped}
      items={data?.items}
      itemKey={(item) => item.id}
      itemText={(item) => item.name}
      show={(item) => (
        <span className={styles.suggestion}>
          <img src={drawingOf({ id: item.version, drawing: item.drawing })} alt="" loading="lazy" />
          <span>
            {item.name}
            <Sub>{item.description}</Sub>
          </span>
        </span>
      )}
      onPick={onPick}
      note={data && noteOf(kind, typed, data)}
    />
  );
}

/** Why there is nothing to choose from, or that there is more than the list shows. */
function noteOf(kind: ItemKind, typed: string, { items, total }: PageLibraryRow) {
  if (total > items.length) {
    return `The first ${items.length} of ${formatNumber(total)}. Type to find others.`;
  }
  if (total > 0) return undefined;
  if (typed) return "Nothing in the library has this name.";
  return `The library has no ${itemKinds[kind].toLowerCase()} yet.`;
}
