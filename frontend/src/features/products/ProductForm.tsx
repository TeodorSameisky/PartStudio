import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link, useNavigate } from "@tanstack/react-router";
import { api, type Lifecycle, type ProductDetail, read } from "@/api";
import { lifecycles } from "@/labels";
import { Actions, Button, ButtonLink } from "@/ui/Button";
import { type Bound, optionsOf, SelectField, TextArea, TextField } from "@/ui/Field";
import { Form, FormError, type FormState, useForm } from "@/ui/Form";
import { notify } from "@/ui/Notices";
import { Page } from "@/ui/Page";
import styles from "./Product.module.css";
import { productQueries } from "./queries";

interface Values {
  name: string;
  lifecycle: Lifecycle;
  tags: string;
  description: string;
}

const route = getRouteApi("/products/$id/edit");

function namesOf(tags: string): string[] {
  return tags
    .split(",")
    .map((tag) => tag.trim())
    .filter(Boolean);
}

export function ProductNew() {
  const navigate = useNavigate();
  const form = useForm({
    initial: { name: "", lifecycle: "development", tags: "", description: "" } as Values,
    send: (values) =>
      read(api.POST("/api/v1/products", { body: { ...values, tags: namesOf(values.tags) } })),
    done: ({ id }) => navigate({ to: "/products/$id", params: { id }, replace: true }),
  });
  return (
    <Page title="New product" size="narrow" trail={[<ListLink key="products" />]}>
      <Form form={form}>
        <Fields form={form} />
        <FormError form={form} />
        <Actions>
          <Button type="submit" look="main" busy={form.busy}>
            Create
          </Button>
          <ButtonLink to="/products" look="quiet">
            Cancel
          </ButtonLink>
        </Actions>
      </Form>
    </Page>
  );
}

export function ProductEdit() {
  const { id } = route.useParams();
  const { data: product } = useSuspenseQuery(productQueries.one(id));
  return (
    <Page
      title={`Edit ${product.name}`}
      size="narrow"
      trail={[
        <ListLink key="products" />,
        <Link key="product" to="/products/$id" params={{ id }}>
          {product.name}
        </Link>,
      ]}
    >
      <EditForm product={product} />
    </Page>
  );
}

function ListLink() {
  return <Link to="/products">Products</Link>;
}

function EditForm({ product }: { product: ProductDetail }) {
  const navigate = useNavigate();
  const { id, name, lifecycle, tags, description, version } = product;
  const form = useForm({
    initial: { name, lifecycle, tags: tags.join(", "), description, reason: "" },
    send: (values) =>
      read(
        api.PUT("/api/v1/products/{product_id}", {
          params: { path: { product_id: id } },
          body: { ...values, tags: namesOf(values.tags), version },
        }),
      ),
    done: (saved) => {
      notify(`${saved.name} was saved.`);
      navigate({ to: "/products/$id", params: { id }, replace: true });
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
        <ButtonLink to="/products/$id" params={{ id }} look="quiet">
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
      <SelectField {...form.field("lifecycle")} label="Lifecycle" options={optionsOf(lifecycles)} />
      <TagsField {...form.field("tags")} />
    </>
  );
}

/** Free words, with the known ones one click away, so that nobody invents a second spelling. */
function TagsField(field: Bound<string>) {
  const { data: tags } = useQuery(productQueries.tags());
  const chosen = namesOf(field.value);
  const others = (tags ?? []).filter(
    (tag) => !chosen.some((one) => one.toLowerCase() === tag.name.toLowerCase()),
  );
  return (
    <div>
      <TextField {...field} label="Tags" hint="Separated by commas" optional />
      {others.length > 0 && (
        <p className={styles.known}>
          Known tags:
          {others.map((tag) => (
            <Button
              key={tag.name}
              look="text"
              aria-label={`Add the tag ${tag.name}`}
              onClick={() => field.onChange([...chosen, tag.name].join(", "))}
            >
              {tag.name}
            </Button>
          ))}
        </p>
      )}
    </div>
  );
}
