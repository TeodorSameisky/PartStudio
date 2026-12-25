import { useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link, Outlet, useLocation } from "@tanstack/react-router";
import { Pencil } from "lucide-react";
import { useMay } from "@/app/session";
import { ChangePicture } from "@/features/shared/Picture";
import { LifecycleText } from "@/features/shared/States";
import { IconLink } from "@/ui/Button";
import { Page } from "@/ui/Page";
import { TagLinks } from "./ProductList";
import { productQueries } from "./queries";

const route = getRouteApi("/products/$id");

const tabNames: Record<string, string> = { health: "Health", cost: "Cost", history: "History" };

/** What all tabs of a product have in common. It stays while people change between them. */
export function ProductLayout() {
  const { id } = route.useParams();
  const { data: product } = useSuspenseQuery(productQueries.one(id));
  const may = useMay();
  const tab = useLocation({ select: ({ pathname }) => tabNames[pathname.split("/")[3] ?? ""] });
  return (
    <Page
      title={product.name}
      tab={tab ? `${tab} of ${product.name}` : product.name}
      lead={product.description}
      trail={[
        <Link key="products" to="/products">
          Products
        </Link>,
      ]}
      meta={
        <>
          <LifecycleText value={product.lifecycle} />
          {product.tags.length > 0 && (
            <span>
              <TagLinks tags={product.tags} />
            </span>
          )}
        </>
      }
      tools={
        product.can_edit && (
          <>
            <IconLink to="/products/$id/edit" params={{ id }} icon={Pencil} label="Edit" />
            <ChangePicture area="products" item={product} />
          </>
        )
      }
      tabs={
        <>
          <Link to="/products/$id" params={{ id }} activeOptions={{ exact: true }}>
            Overview
          </Link>
          {may("part.view") && (
            <Link to="/products/$id/health" params={{ id }}>
              Health
            </Link>
          )}
          {may("cost.view") && (
            <Link to="/products/$id/cost" params={{ id }}>
              Cost
            </Link>
          )}
          <Link to="/products/$id/history" params={{ id }}>
            History
          </Link>
        </>
      }
    >
      <Outlet />
    </Page>
  );
}
