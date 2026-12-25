import { keepPreviousData, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link } from "@tanstack/react-router";
import { Plus, X } from "lucide-react";
import type { ProductRow } from "@/api";
import { useMay } from "@/app/session";
import { PcbLink, Pictured, Several, Sub } from "@/features/shared/Names";
import { pictureOf } from "@/features/shared/Picture";
import { LifecycleText } from "@/features/shared/States";
import { Button, IconButton, IconLink } from "@/ui/Button";
import { Loaded } from "@/ui/Feedback";
import { FilterSelect, Filters, optionsOf, SearchField } from "@/ui/Field";
import { Page } from "@/ui/Page";
import { Pager } from "@/ui/Pager";
import { type Column, Table } from "@/ui/Table";
import styles from "./Product.module.css";
import { lifecycleFilters, type ProductSearch, productQueries } from "./queries";

const route = getRouteApi("/products");

const columns: Column<ProductRow>[] = [
  {
    key: "name",
    header: "Name",
    main: true,
    cell: (product) => (
      <Pictured source={pictureOf("products", product)}>
        <Link to="/products/$id" params={{ id: product.id }}>
          {product.name}
        </Link>
        {product.description && <Sub>{product.description}</Sub>}
      </Pictured>
    ),
  },
  {
    key: "lifecycle",
    header: "Lifecycle",
    cell: (product) => <LifecycleText value={product.lifecycle} />,
  },
  { key: "tags", header: "Tags", cell: (product) => <TagLinks tags={product.tags} /> },
  {
    key: "pcbs",
    header: "PCBs",
    cell: (product) => (
      <Several items={product.pcbs} itemKey={(pcb) => pcb.id}>
        {(pcb) => <PcbLink pcb={pcb} />}
      </Several>
    ),
  },
];

/** Every tag leads to the other products that have it. */
export function TagLinks({ tags }: { tags: string[] }) {
  return (
    <Several items={tags} itemKey={(tag) => tag}>
      {(tag) => (
        <Link to="/products" search={{ tag: [tag] }}>
          {tag}
        </Link>
      )}
    </Several>
  );
}

export function ProductList() {
  const search = route.useSearch();
  const navigate = route.useNavigate();
  const may = useMay();
  const { data: tags } = useSuspenseQuery(productQueries.tags());
  const found = useQuery({ ...productQueries.list(search), placeholderData: keepPreviousData });
  const change = (changes: ProductSearch) =>
    navigate({ search: (before) => ({ ...before, page: undefined, ...changes }), replace: true });
  const chosen = search.tag ?? [];
  const setTags = (next: string[]) => change({ tag: next.length > 0 ? next : undefined });
  const filtered = Boolean(search.q || search.lifecycle || chosen.length > 0);

  return (
    <Page
      title="Products"
      size="fill"
      tools={may("product.edit") && <IconLink to="/products/new" icon={Plus} label="New product" />}
    >
      <Filters>
        <SearchField
          label="Name, description, tag"
          value={search.q ?? ""}
          onChange={(q) => change({ q: q || undefined })}
        />
        <FilterSelect
          plain
          label="Lifecycle"
          any="Any lifecycle"
          value={search.lifecycle}
          options={optionsOf(lifecycleFilters)}
          onChange={(lifecycle) => change({ lifecycle })}
        />
        <FilterSelect
          plain
          label="Tag"
          any={chosen.length > 0 ? "And another tag" : "Any tag"}
          value={undefined}
          options={tags
            .filter((tag) => !chosen.includes(tag.name))
            .map((tag) => [tag.name, `${tag.name} (${tag.products})`])}
          onChange={(tag) => tag && setTags([...chosen, tag])}
        />
        {chosen.map((tag) => (
          <span key={tag} className={styles.chosen}>
            {tag}
            <IconButton
              icon={X}
              label={`Without the tag ${tag}`}
              hint="Remove"
              onClick={() => setTags(chosen.filter((one) => one !== tag))}
            />
          </span>
        ))}
      </Filters>
      <Loaded query={found}>
        {(data) => (
          <>
            <Table
              fill
              middle
              label="Products"
              columns={columns}
              rows={data.items}
              rowKey={(product) => product.id}
              busy={found.isPlaceholderData}
              empty={
                filtered ? (
                  <>
                    No product matches.{" "}
                    <Button look="text" onClick={() => navigate({ search: {} })}>
                      Remove all filters
                    </Button>
                  </>
                ) : (
                  "There are no products yet."
                )
              }
            />
            <Pager
              page={data.page}
              pageSize={data.page_size}
              total={data.total}
              one="product"
              onPage={(page) => navigate({ search: (before) => ({ ...before, page }) })}
            />
          </>
        )}
      </Loaded>
    </Page>
  );
}
