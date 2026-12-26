import { useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi } from "@tanstack/react-router";
import { History } from "@/features/shared/History";
import { Button } from "@/ui/Button";
import { FilterSelect, Filters, FilterText, SearchField } from "@/ui/Field";
import { Section } from "@/ui/Page";
import { type AuditSearch, adminQueries } from "./queries";

const route = getRouteApi("/admin/audit-log");
const SYSTEM = "system";
const AI = "ai";

/** Everything that was changed, by whom, and why. */
export function AuditTab() {
  const search = route.useSearch();
  const navigate = route.useNavigate();
  const { data: filters } = useSuspenseQuery(adminQueries.eventFilters());
  const change = (changes: AuditSearch) =>
    navigate({ search: (before) => ({ ...before, page: undefined, ...changes }), replace: true });
  const { page: _, ...chosen } = search;
  const filtered = Object.values(chosen).some((value) => value !== undefined);
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  return (
    <Section title="Audit log" note={`Nothing here can be changed. Times are in ${zone}.`}>
      <Filters>
        <SearchField
          label="Item, action, value or reason"
          value={search.q ?? ""}
          onChange={(q) => change({ q: q || undefined })}
        />
        <FilterSelect
          plain
          label="Person"
          any="Everybody"
          value={search.system ? SYSTEM : search.ai ? AI : search.person}
          options={[
            [SYSTEM, "PartStudio itself"],
            [AI, "Anybody via an AI client"],
            ...filters.people.map((one) => [one.id, one.name] as const),
          ]}
          onChange={(person) =>
            change({
              person: person === SYSTEM || person === AI ? undefined : person,
              system: person === SYSTEM || undefined,
              ai: person === AI || undefined,
            })
          }
        />
        <FilterSelect
          plain
          label="Area"
          any="Everything"
          value={search.area}
          options={filters.areas.map((one) => [one.code, one.name])}
          onChange={(area) => change({ area })}
        />
        <FilterText
          label="From"
          type="date"
          value={search.first ?? ""}
          onChange={(first) => change({ first: first || undefined })}
        />
        <FilterText
          label="To"
          type="date"
          value={search.last ?? ""}
          onChange={(last) => change({ last: last || undefined })}
        />
        {filtered && (
          <Button look="quiet" onClick={() => navigate({ search: {} })}>
            Remove all filters
          </Button>
        )}
      </Filters>
      <History
        level={3}
        query={adminQueries.events(search)}
        onPage={(page) => navigate({ search: (before) => ({ ...before, page }) })}
        empty={filtered ? "Nothing matches." : "Nothing has happened yet."}
      />
    </Section>
  );
}
