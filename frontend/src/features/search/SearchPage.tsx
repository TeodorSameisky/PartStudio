import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { getRouteApi, Link, useRouter } from "@tanstack/react-router";
import { queryClient, type SearchArea } from "@/api";
import { count } from "@/format";
import { Loaded } from "@/ui/Feedback";
import { Filters, SearchField } from "@/ui/Field";
import { Page, Section } from "@/ui/Page";
import { Table } from "@/ui/Table";
import { areaNames, searchQuery } from "./queries";

const route = getRouteApi("/search");
const MOST = 20;

const lists = {
  parts: "/parts",
  mpns: "/mpns",
  library: "/library",
  products: "/products",
  pcbs: "/pcbs",
} as const satisfies Record<SearchArea["area"], string>;

/** Everything that fits, area by area. The quick search on every page leads here. */
export function SearchPage() {
  const { q = "" } = route.useSearch();
  const navigate = route.useNavigate();
  const router = useRouter();
  const found = useQuery({ ...searchQuery(q, MOST), placeholderData: keepPreviousData });

  /** Enter leads to the only thing that can be meant. */
  const open = async (text: string) => {
    const { only } = await queryClient.fetchQuery(searchQuery(text, MOST));
    if (only) router.history.push(only);
  };

  return (
    <Page title="Search" tab={q ? `${q} · Search` : "Search"}>
      <Filters>
        <SearchField
          autoFocus
          label="Part number, MPN, value, product…"
          value={q}
          onChange={(text) => navigate({ search: { q: text || undefined }, replace: true })}
          onEnter={open}
        />
      </Filters>
      {q && (
        <Loaded query={found}>
          {({ areas }) =>
            areas.some((area) => area.total > 0) ? (
              areas
                .filter((area) => area.total > 0)
                .map((area) => <Area key={area.area} area={area} q={q} />)
            ) : (
              <p role="status">Nothing found for “{q}”.</p>
            )
          }
        </Loaded>
      )}
    </Page>
  );
}

function Area({ area, q }: { area: SearchArea; q: string }) {
  const title = areaNames[area.area];
  return (
    <Section title={title}>
      <Table
        label={title}
        columns={[
          {
            key: "name",
            header: "Name",
            main: true,
            cell: (hit) => <Link to={hit.link}>{hit.name}</Link>,
          },
          { key: "about", header: "Description", cell: (hit) => hit.about },
        ]}
        rows={area.items}
        rowKey={(hit) => hit.key}
      />
      {area.total > area.items.length && (
        <p>
          <Link to={lists[area.area]} search={{ q }}>
            Show all {count(area.total, "result")}
          </Link>
        </p>
      )}
    </Section>
  );
}
