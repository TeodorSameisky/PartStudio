import { Link, useNavigate } from "@tanstack/react-router";
import { api, type CategoryDetail, read } from "@/api";
import { Actions, Button, ButtonLink } from "@/ui/Button";
import { CheckField, TextField } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";
import { Page } from "@/ui/Page";

export function CategoryNew() {
  const navigate = useNavigate();
  const form = useForm({
    initial: { code: "", name: "", description: "", active: true },
    send: (body) => read(api.POST("/api/v1/categories", { body })),
    done: ({ code }) =>
      navigate({ to: "/admin/categories/$code", params: { code }, replace: true }),
  });
  return (
    <Page
      title="New category"
      size="narrow"
      trail={[
        <Link key="categories" to="/admin/categories">
          Categories
        </Link>,
      ]}
    >
      <Form form={form}>
        <TextField
          {...form.field("code")}
          label="Code"
          hint="Four digits. Part numbers can contain it, so it cannot be changed later."
          short
        />
        <TextField {...form.field("name")} label="Name" />
        <TextField {...form.field("description")} label="Description" optional />
        <FormError form={form} />
        <Actions>
          <Button type="submit" look="main" busy={form.busy}>
            Create
          </Button>
          <ButtonLink to="/admin/categories" look="quiet">
            Cancel
          </ButtonLink>
        </Actions>
      </Form>
    </Page>
  );
}

export function CategoryEdit({ category, close }: { category: CategoryDetail; close: () => void }) {
  const { code, name, description, active } = category;
  const form = useForm({
    initial: { name, description, active },
    send: (body) =>
      read(api.PUT("/api/v1/categories/{code}", { params: { path: { code } }, body })),
    done: close,
  });
  return (
    <Form form={form} guard={false}>
      <TextField {...form.field("name")} label="Name" />
      <TextField {...form.field("description")} label="Description" optional />
      <CheckField {...form.field("active")} label="New parts can be created in it" />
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
