import { useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link } from "@tanstack/react-router";
import { History } from "@/features/shared/History";
import { Page } from "@/ui/Page";
import { mpnQueries } from "./queries";

const route = getRouteApi("/mpns/$id/history");

export function MpnHistory() {
  const { id } = route.useParams();
  const { page } = route.useSearch();
  const navigate = route.useNavigate();
  const { data: mpn } = useSuspenseQuery(mpnQueries.one(id));
  return (
    <Page
      title={`History of ${mpn.mpn}`}
      trail={[
        <Link key="mpns" to="/mpns">
          MPNs
        </Link>,
        <Link key="mpn" to="/mpns/$id" params={{ id }}>
          {mpn.mpn}
        </Link>,
      ]}
    >
      <History
        of={`${mpn.manufacturer} ${mpn.mpn}`}
        query={mpnQueries.history(id, page)}
        onPage={(next) => navigate({ search: { page: next } })}
      />
    </Page>
  );
}
