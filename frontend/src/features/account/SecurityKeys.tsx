import { useSuspenseQuery } from "@tanstack/react-query";
import { Plus, X } from "lucide-react";
import { api, read, type SecurityKey } from "@/api";
import { useSession } from "@/app/session";
import { securityKeysQuery } from "@/features/shared/queries";
import { Actions, Button, IconButton } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { PasswordField, TextField } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";
import { Section } from "@/ui/Page";
import { type Column, Table } from "@/ui/Table";
import { Day } from "@/ui/Time";
import { createKey, whyNoKeys } from "./security-key";

/** For the only account with a password. Everybody else has the second factor of the provider. */
export function SecurityKeys() {
  const { data: keys } = useSuspenseQuery(securityKeysQuery);
  const problem = whyNoKeys();
  const columns: Column<SecurityKey>[] = [
    { key: "name", header: "Name", main: true, cell: (key) => key.name },
    { key: "added", header: "Added", tight: true, cell: (key) => <Day at={key.added_at} /> },
    {
      key: "used",
      header: "Last used",
      tight: true,
      cell: (key) => (key.last_used_at ? <Day at={key.last_used_at} /> : "Never"),
    },
    {
      key: "actions",
      header: "Actions",
      actions: true,
      cell: (key) => (
        <Dialog
          trigger={<IconButton icon={X} label={`Remove ${key.name}`} hint="Remove" />}
          title={`Remove ${key.name}?`}
          text={
            keys.length === 1
              ? "After that, your password alone is enough to sign in."
              : "After that, you can no longer sign in with it."
          }
        >
          {(close) => <RemoveForm id={key.id} close={close} />}
        </Dialog>
      ),
    },
  ];
  return (
    <Section
      title="Security keys"
      note={noteFor(keys.length)}
      tools={
        <Dialog
          trigger={<IconButton icon={Plus} label="Add a security key" />}
          title="Add a security key"
          text={problem ?? "After that, the browser asks you to connect the key and touch it."}
        >
          {(close) => !problem && <AddForm close={close} />}
        </Dialog>
      }
    >
      <Table
        label="Security keys"
        columns={columns}
        rows={keys}
        rowKey={(key) => String(key.id)}
        empty="No key yet. Your password alone is enough to sign in."
      />
    </Section>
  );
}

function noteFor(keys: number): string {
  if (keys === 0) {
    return "With a security key, such as a YubiKey, a stolen password is not enough to sign in.";
  }
  if (keys === 1) {
    return "Signing in needs your password and this key. Add a second one and keep it in a safe place, in case you lose this one.";
  }
  return "Signing in needs your password and one of these keys.";
}

function AddForm({ close }: { close: () => void }) {
  const { username } = useSession();
  const form = useForm({
    initial: { name: "", password: "" },
    send: async ({ name, password }) => {
      const options = await read(
        api.POST("/api/v1/session/security-keys/options", { body: { password } }),
      );
      const credential = await createKey(options);
      return read(api.POST("/api/v1/session/security-keys", { body: { name, credential } }));
    },
    done: close,
  });
  return (
    <Form form={form} guard={false}>
      <TextField
        {...form.field("name")}
        label="Name"
        placeholder="YubiKey on my key ring"
        maxLength={100}
        autoFocus
      />
      <PasswordField {...form.field("password")} label="Your password" username={username} />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          Add
        </Button>
        <Button onClick={close}>Cancel</Button>
      </Actions>
    </Form>
  );
}

function RemoveForm({ id, close }: { id: number; close: () => void }) {
  const { username } = useSession();
  const form = useForm({
    initial: { password: "" },
    send: (body) =>
      read(
        api.POST("/api/v1/session/security-keys/{key_id}/remove", {
          params: { path: { key_id: id } },
          body,
        }),
      ),
    done: close,
  });
  return (
    <Form form={form} guard={false}>
      <PasswordField
        {...form.field("password")}
        label="Your password"
        username={username}
        autoFocus
      />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="bad" busy={form.busy}>
          Remove
        </Button>
        <Button onClick={close}>Cancel</Button>
      </Actions>
    </Form>
  );
}
