import { useSuspenseQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { Plus } from "lucide-react";
import type { CategoryInfo } from "@/api";
import { categoryQueries } from "@/features/parts/queries";
import { Sub } from "@/features/shared/Names";
import { count } from "@/format";
import { IconLink } from "@/ui/Button";
import { Muted } from "@/ui/Feedback";
import { Section } from "@/ui/Page";
import { type Column, Table } from "@/ui/Table";

const columns: Column<CategoryInfo>[] = [
  { key: "code", header: "Code", main: true, tight: true, cell: (one) => one.code },
  {
    key: "name",
    header: "Name",
    cell: (one) => (
      <>
        <Link to="/admin/categories/$code" params={{ code: one.code }}>
          {one.name}
        </Link>
        {one.description && <Sub>{one.description}</Sub>}
      </>
    ),
  },
  {
    key: "parameters",
    header: "Parameters",
    cell: (one) => one.parameters.map((parameter) => parameter.name).join(", "),
  },
  {
    key: "parts",
    header: "Parts",
    tight: true,
    cell: (one) => (
      <Link to="/parts" search={{ category: one.code }}>
        {count(one.parts, "part")}
      </Link>
    ),
  },
  {
    key: "active",
    header: "New parts",
    tight: true,
    cell: (one) => (one.active ? "Yes" : <Muted>Closed</Muted>),
  },
];

export function CategoriesTab() {
  const { data: categories } = useSuspenseQuery(categoryQueries.all());
  return (
    <Section
      title="Categories"
      note="Every part belongs to a category, which says what is known about it."
      tools={<IconLink to="/admin/categories/new" icon={Plus} label="New category" />}
    >
      <Table
        label="Categories"
        columns={columns}
        rows={categories}
        rowKey={(one) => one.code}
        empty="There are no categories yet. Create one before the first part."
      />
    </Section>
  );
}
