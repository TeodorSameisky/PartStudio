import { useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link, useNavigate } from "@tanstack/react-router";
import { api, type PcbDetail, read } from "@/api";
import { Actions, Button, ButtonLink } from "@/ui/Button";
import { TextArea, TextField } from "@/ui/Field";
import { Form, FormError, type FormState, useForm } from "@/ui/Form";
import { notify } from "@/ui/Notices";
import { Page } from "@/ui/Page";
import { pcbQueries } from "./queries";

interface Values {
  name: string;
  description: string;
  repository_url: string;
}

const route = getRouteApi("/pcbs/$id/edit");

export function PcbNew() {
  const navigate = useNavigate();
  const form = useForm({
    initial: { name: "", description: "", repository_url: "" },
    send: (body) => read(api.POST("/api/v1/pcbs", { body })),
    // Its page then asks for the first revision.
    done: ({ id }) => navigate({ to: "/pcbs/$id", params: { id }, replace: true }),
  });
  return (
    <Page title="New PCB" size="narrow" trail={[<ListLink key="pcbs" />]}>
      <Form form={form}>
        <Fields form={form} />
        <FormError form={form} />
        <Actions>
          <Button type="submit" look="main" busy={form.busy}>
            Create
          </Button>
          <ButtonLink to="/pcbs" look="quiet">
            Cancel
          </ButtonLink>
        </Actions>
      </Form>
    </Page>
  );
}

export function PcbEdit() {
  const { id } = route.useParams();
  const { data: pcb } = useSuspenseQuery(pcbQueries.one(id));
  return (
    <Page
      title={`Edit ${pcb.name}`}
      size="narrow"
      trail={[
        <ListLink key="pcbs" />,
        <Link key="pcb" to="/pcbs/$id" params={{ id }}>
          {pcb.name}
        </Link>,
      ]}
    >
      <EditForm pcb={pcb} />
    </Page>
  );
}

function ListLink() {
  return <Link to="/pcbs">PCBs</Link>;
}

function EditForm({ pcb }: { pcb: PcbDetail }) {
  const navigate = useNavigate();
  const { id, name, description, repository_url, version } = pcb;
  const form = useForm({
    initial: { name, description, repository_url, reason: "" },
    send: (values) =>
      read(
        api.PUT("/api/v1/pcbs/{pcb_id}", {
          params: { path: { pcb_id: id } },
          body: { ...values, version },
        }),
      ),
    done: (saved) => {
      notify(`${saved.name} was saved.`);
      navigate({ to: "/pcbs/$id", params: { id }, replace: true });
    },
  });
  return (
    <Form form={form}>
      <Fields form={form} />
      <TextField {...form.field("reason")} label="What do you change, and why?" />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          Save
        </Button>
        <ButtonLink to="/pcbs/$id" params={{ id }} look="quiet">
          Cancel
        </ButtonLink>
      </Actions>
    </Form>
  );
}

function Fields({ form }: { form: FormState<Values> }) {
  return (
    <>
      <TextField {...form.field("name")} label="Name" />
      <TextArea {...form.field("description")} label="Description" optional rows={2} />
      <TextField
        {...form.field("repository_url")}
        label="Repository"
        hint="The address of the design files, for example in Git"
        type="url"
        optional
      />
    </>
  );
}
