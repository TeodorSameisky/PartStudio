import type { PcbRevisionData, PcbRevisionDetail } from "@/api";
import { Actions, Button } from "@/ui/Button";
import { TextArea, TextField } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";

/** What people enter about a revision, for a new one and for a draft. */
export function RevisionForm({
  initial,
  button,
  send,
  done,
}: {
  initial: Required<PcbRevisionData>;
  button: string;
  send: (values: Required<PcbRevisionData>) => Promise<PcbRevisionDetail>;
  done: (saved: PcbRevisionDetail) => void;
}) {
  const form = useForm({ initial, send, done });
  return (
    <Form form={form} guard={false}>
      <TextField {...form.field("name")} label="Revision" short />
      <TextArea {...form.field("notes")} label="What is new" optional rows={2} />
      <TextField {...form.field("repository_ref")} label="Tag or commit" optional />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          {button}
        </Button>
      </Actions>
    </Form>
  );
}

/** A guess that is right for most: B after A, 3 after 2. Other schemes are typed. */
export function nextName(revisions: readonly { name: string; created_at: string }[]): string {
  const newest = revisions.toSorted((one, other) => other.created_at.localeCompare(one.created_at));
  const last = newest[0]?.name;
  if (last === undefined) return "A";
  if (/^[A-Y]$/.test(last)) return String.fromCharCode(last.charCodeAt(0) + 1);
  return /^\d{1,4}$/.test(last) ? String(Number(last) + 1) : "";
}
