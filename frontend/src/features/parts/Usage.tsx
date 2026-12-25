import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { getRouteApi } from "@tanstack/react-router";
import type { UsedInProduct, UsedOnPcb } from "@/api";
import { PcbLink, ProductLink, RevisionLink, Several } from "@/features/shared/Names";
import { count, formatNumber } from "@/format";
import { Loaded } from "@/ui/Feedback";
import { CheckField, CheckRow } from "@/ui/Field";
import { Section } from "@/ui/Page";
import { type Column, Table } from "@/ui/Table";
import { partQueries, type UsageSearch } from "./queries";

const route = getRouteApi("/parts/$kpn");

const columns: Column<UsedOnPcb>[] = [
  { key: "pcb", header: "PCB", main: true, cell: (use) => <PcbLink pcb={use.pcb} /> },
  {
    key: "revision",
    header: "Revision",
    tight: true,
    cell: (use) => (
      <>
        <RevisionLink revision={use.revision} />
        {use.replaced && " (replaced)"}
      </>
    ),
  },
  {
    key: "quantity",
    header: "Per PCB",
    numeric: true,
    cell: (use) => formatNumber(use.quantity),
  },
  { key: "references", header: "References", cell: (use) => use.references },
  {
    key: "products",
    header: "Products",
    cell: (use) => <Products products={use.products} />,
  },
];

const direct: Column<UsedInProduct>[] = [
  {
    key: "product",
    header: "Product",
    main: true,
    cell: (product) => <ProductLink product={product} />,
  },
  {
    key: "quantity",
    header: "Per product",
    numeric: true,
    cell: (product) => formatNumber(product.quantity),
  },
];

function Products({ products }: { products: UsedInProduct[] }) {
  return (
    <Several items={products} itemKey={(one) => one.id}>
      {(one) => (
        <>
          <ProductLink product={one} />
          {` × ${formatNumber(one.quantity)}`}
        </>
      )}
    </Several>
  );
}

/** The boards and products with this part. What is no longer current is only listed if wanted. */
export function Usage({ kpn }: { kpn: string }) {
  const search = route.useSearch();
  const navigate = route.useNavigate();
  const found = useQuery({
    ...partQueries.usage(kpn, search),
    placeholderData: keepPreviousData,
  });
  const { replaced = 0, discontinued = 0 } = found.data ?? {};
  const show = (more: UsageSearch) =>
    navigate({ search: (before) => ({ ...before, ...more }), replace: true, resetScroll: false });
  return (
    <Section
      title="Where used"
      tools={
        <CheckRow label="What to list as well">
          {replaced > 0 && (
            <CheckField
              name="replaced"
              label={`With ${count(replaced, "replaced revision")}`}
              value={search.replaced ?? false}
              onChange={(on) => show({ replaced: on || undefined })}
            />
          )}
          {discontinued > 0 && (
            <CheckField
              name="discontinued"
              label={`With ${count(discontinued, "discontinued product")}`}
              value={search.discontinued ?? false}
              onChange={(on) => show({ discontinued: on || undefined })}
            />
          )}
        </CheckRow>
      }
    >
      <Loaded query={found}>
        {(usage) =>
          usage.on_pcbs.length + usage.directly.length === 0 ? (
            <Table
              label="Where used"
              columns={columns}
              rows={[]}
              rowKey={() => ""}
              empty={
                replaced + discontinued > 0
                  ? "On no current BOM and in no current product."
                  : "On no BOM and in no product."
              }
            />
          ) : (
            <>
              {usage.on_pcbs.length > 0 && (
                <Table
                  label="Where used"
                  columns={columns}
                  rows={usage.on_pcbs}
                  rowKey={(use) => use.revision.id}
                />
              )}
              {usage.directly.length > 0 && (
                <Table
                  label="Used in products without a PCB"
                  columns={direct}
                  rows={usage.directly}
                  rowKey={(product) => product.id}
                />
              )}
            </>
          )
        }
      </Loaded>
    </Section>
  );
}
