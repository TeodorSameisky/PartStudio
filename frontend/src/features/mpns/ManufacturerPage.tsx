import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link, useNavigate } from "@tanstack/react-router";
import { Merge, Pencil, X } from "lucide-react";
import { useState } from "react";
import { api, type ManufacturerDetail, type NamedRef, read, type Spelling } from "@/api";
import { useMay } from "@/app/session";
import { Several } from "@/features/shared/Names";
import { manufacturerNames } from "@/features/shared/queries";
import { count } from "@/format";
import { ActionDialog } from "@/ui/ActionDialog";
import { Actions, Button, IconButton } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { Muted } from "@/ui/Feedback";
import { TextArea, TextField } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";
import { notify } from "@/ui/Notices";
import { Banner, Page, Section } from "@/ui/Page";
import { Suggest } from "@/ui/Suggest";
import { type Column, Table } from "@/ui/Table";
import { ManufacturerLink } from "./ManufacturerList";
import { manufacturerQueries } from "./queries";

const route = getRouteApi("/manufacturers/$id");

export function ManufacturerPage() {
  const { id } = route.useParams();
  const { data: maker } = useSuspenseQuery(manufacturerQueries.one(id));
  const may = useMay();

  const columns: Column<Spelling>[] = [
    { key: "name", header: "Spelling", main: true, cell: (one) => one.name },
    {
      key: "actions",
      header: "Actions",
      actions: true,
      cell: (one) =>
        !one.is_name && may("source.draft") && <RemoveSpelling maker={maker} spelling={one} />,
    },
  ];

  return (
    <Page
      title={maker.name}
      size="narrow"
      trail={[
        <Link key="makers" to="/manufacturers">
          Manufacturers
        </Link>,
      ]}
      meta={
        <Link to="/mpns" search={{ q: maker.name }}>
          {count(maker.mpns, "MPN")}
        </Link>
      }
      tools={
        <>
          {may("source.draft") && (
            <Dialog
              trigger={<IconButton icon={Pencil} label="Change the name or add a spelling" />}
              title={maker.name}
            >
              {(close) => <EditForm maker={maker} close={close} />}
            </Dialog>
          )}
          {may("source.approve") && (
            <Dialog
              trigger={<IconButton icon={Merge} label="Merge with another manufacturer" />}
              title={`Merge ${maker.name}`}
              text="Its MPNs and spellings move to the other manufacturer. This cannot be undone."
            >
              {(close) => <MergeForm maker={maker} close={close} />}
            </Dialog>
          )}
        </>
      }
    >
      {maker.similar.length > 0 && (
        <Banner>
          Looks like{" "}
          <Several items={maker.similar} itemKey={(one) => one.id}>
            {(one) => <ManufacturerLink maker={one} />}
          </Several>
          . <Muted>If it is the same company, merge them.</Muted>
        </Banner>
      )}
      <Section title="Spellings" note="All of them are recognised in forms, files and prices.">
        <Table
          label="Spellings"
          columns={columns}
          rows={maker.spellings}
          rowKey={(one) => one.id}
        />
      </Section>
    </Page>
  );
}

function RemoveSpelling({ maker, spelling }: { maker: ManufacturerDetail; spelling: Spelling }) {
  return (
    <ActionDialog
      trigger={<IconButton icon={X} label={`Remove ${spelling.name}`} hint="Remove" />}
      title={`Remove “${spelling.name}”?`}
      button="Remove"
      bad
      send={(reason) =>
        read(
          api.PUT("/api/v1/manufacturers/{manufacturer_id}", {
            params: { path: { manufacturer_id: maker.id } },
            body: { name: maker.name, add: "", remove: spelling.id, reason },
          }),
        )
      }
    />
  );
}

function EditForm({ maker, close }: { maker: ManufacturerDetail; close: () => void }) {
  const form = useForm({
    initial: { name: maker.name, add: "", reason: "" },
    send: (body) =>
      read(
        api.PUT("/api/v1/manufacturers/{manufacturer_id}", {
          params: { path: { manufacturer_id: maker.id } },
          body,
        }),
      ),
    done: close,
  });
  return (
    <Form form={form} guard={false}>
      <TextField
        {...form.field("name")}
        label="Name"
        hint="The old name stays as another spelling."
      />
      <TextField {...form.field("add")} label="Another spelling" optional />
      <TextArea {...form.field("reason")} label="Reason" rows={2} />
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

function MergeForm({ maker, close }: { maker: ManufacturerDetail; close: () => void }) {
  const navigate = useNavigate();
  const [other, setOther] = useState<NamedRef>();
  const form = useForm({
    initial: { name: "", reason: "" },
    send: async ({ name, reason }) => {
      if (other?.name !== name) throw new Error("Choose a manufacturer from the list.");
      return read(
        api.POST("/api/v1/manufacturers/{manufacturer_id}/merge", {
          params: { path: { manufacturer_id: other.id } },
          body: { other: maker.id, reason },
        }),
      );
    },
    done: ({ id, name }) => {
      notify(`${maker.name} is now a spelling of ${name}.`);
      navigate({ to: "/manufacturers/$id", params: { id }, replace: true });
    },
  });
  const [typed, setTyped] = useState("");
  const { data: makers } = useQuery(manufacturerNames(typed));
  // As long as nobody looks for another, one with a similar name is the most likely one.
  const likely = !typed && maker.similar.length > 0 ? maker.similar : makers;
  return (
    <Form form={form} guard={false}>
      <Suggest
        {...form.field("name")}
        label="Manufacturer that stays"
        autoFocus
        onSearch={setTyped}
        items={likely?.filter((one) => one.id !== maker.id)}
        itemKey={(one) => one.id}
        itemText={(one) => one.name}
        onPick={setOther}
      />
      <TextArea {...form.field("reason")} label="Reason" rows={2} />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="bad" busy={form.busy}>
          Merge
        </Button>
        <Button onClick={close}>Cancel</Button>
      </Actions>
    </Form>
  );
}
