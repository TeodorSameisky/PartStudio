import { useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link } from "@tanstack/react-router";
import { Pencil, Plus, X } from "lucide-react";
import { api, type CategoryDetail, type ParameterDetail, read } from "@/api";
import { categoryQueries } from "@/features/parts/queries";
import { Sub } from "@/features/shared/Names";
import { count } from "@/format";
import { parameterKinds } from "@/labels";
import { ActionDialog } from "@/ui/ActionDialog";
import { IconButton } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { Muted } from "@/ui/Feedback";
import { Page, Section } from "@/ui/Page";
import { type Column, Table } from "@/ui/Table";
import { CategoryEdit } from "./CategoryForm";
import { ParameterForm } from "./ParameterForm";

const route = getRouteApi("/admin/categories/$code");

export function CategoryPage() {
  const { code } = route.useParams();
  const { data: category } = useSuspenseQuery(categoryQueries.one(code));
  return (
    <Page
      title={`${category.code} ${category.name}`}
      lead={category.description}
      trail={[
        <Link key="categories" to="/admin/categories">
          Categories
        </Link>,
      ]}
      meta={
        <>
          <Link to="/parts" search={{ category: code }}>
            {count(category.parts, "part")}
          </Link>
          {!category.active && <Muted>Closed for new parts</Muted>}
        </>
      }
      tools={
        <Dialog trigger={<IconButton icon={Pencil} label="Edit" />} title={category.name}>
          {(close) => <CategoryEdit category={category} close={close} />}
        </Dialog>
      }
    >
      <Parameters category={category} />
    </Page>
  );
}

function Parameters({ category }: { category: CategoryDetail }) {
  const columns: Column<ParameterDetail>[] = [
    { key: "name", header: "Name", main: true, cell: (one) => one.name },
    {
      key: "kind",
      header: "Kind",
      cell: (one) => (
        <>
          {parameterKinds[one.kind]}
          {one.unit && `, in ${one.unit}`}
          {one.choices.length > 0 && <Sub>{one.choices.join(", ")}</Sub>}
        </>
      ),
    },
    { key: "required", header: "Required", cell: (one) => (one.required ? "Yes" : "No") },
    {
      key: "active",
      header: "In use",
      cell: (one) => (one.active ? "Yes" : <Muted>No longer asked for</Muted>),
    },
    {
      key: "actions",
      header: "Actions",
      actions: true,
      cell: (one) => (
        <>
          <Dialog
            trigger={<IconButton icon={Pencil} label={`Edit ${one.name}`} hint="Edit" />}
            title={one.name}
          >
            {(close) => <ParameterForm code={category.code} parameter={one} close={close} />}
          </Dialog>
          {!one.has_values && <RemoveParameter parameter={one} />}
        </>
      ),
    },
  ];
  return (
    <Section
      title="Parameters"
      note="Every part of this category has these values. They can be filtered in the part list."
      tools={
        <Dialog trigger={<IconButton icon={Plus} label="Add a parameter" />} title="New parameter">
          {(close) => <ParameterForm code={category.code} close={close} />}
        </Dialog>
      }
    >
      <Table
        label="Parameters"
        columns={columns}
        rows={category.parameters}
        rowKey={(one) => one.id}
        empty="Parts of this category only have a description."
      />
    </Section>
  );
}

function RemoveParameter({ parameter }: { parameter: ParameterDetail }) {
  return (
    <ActionDialog
      trigger={<IconButton icon={X} label={`Remove ${parameter.name}`} hint="Remove" />}
      title={`Remove ${parameter.name}?`}
      text="No part has a value for it yet."
      button="Remove"
      bad
      reason={false}
      send={() =>
        read(
          api.DELETE("/api/v1/parameters/{parameter_id}", {
            params: { path: { parameter_id: parameter.id } },
          }),
        )
      }
    />
  );
}
