import { keepPreviousData, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link } from "@tanstack/react-router";
import { Plus } from "lucide-react";
import type { CategoryInfo, ParameterInfo, PartRow } from "@/api";
import { useMay } from "@/app/session";
import { PartLink, Sub } from "@/features/shared/Names";
import { StateStatus } from "@/features/shared/States";
import { partStatuses } from "@/labels";
import { Button, IconLink } from "@/ui/Button";
import { ErrorText, Loading } from "@/ui/Feedback";
import { FilterSelect, Filters, FilterText, optionsOf, SearchField } from "@/ui/Field";
import { Page } from "@/ui/Page";
import { Pager } from "@/ui/Pager";
import { Status } from "@/ui/Status";
import { type Column, Table } from "@/ui/Table";
import styles from "./PartList.module.css";
import { categoryQueries, organisationQueries, type PartSearch, partQueries } from "./queries";

const route = getRouteApi("/parts");

/** Finds parts by text, category, status and the values of their parameters. */
export function PartList() {
  const search = route.useSearch();
  const navigate = route.useNavigate();
  const may = useMay();
  const { data: categories } = useSuspenseQuery(categoryQueries.all());
  const { data: organisations } = useSuspenseQuery(organisationQueries.all());
  const category = categories.find((one) => one.code === search.category);
  const parameters = category?.parameters ?? [];
  const several = organisations.length > 1 && !search.organisation;
  const found = useQuery({ ...partQueries.list(search), placeholderData: keepPreviousData });

  // Another filter starts at the first page. Typing does not fill the history of the browser.
  const change = (changes: PartSearch) =>
    navigate({ search: (before) => ({ ...before, page: undefined, ...changes }), replace: true });
  const choose = (code: string | undefined) =>
    change({ category: code, value: undefined, sort: undefined });

  return (
    <Page
      title="Parts"
      size="fill"
      tools={
        may("part.draft") && (
          <IconLink
            to="/parts/new"
            search={{ category: search.category, organisation: search.organisation }}
            icon={Plus}
            label="New part"
          />
        )
      }
    >
      <div className={styles.browser}>
        <Categories categories={categories} chosen={search.category} />
        <div className={styles.found}>
          <Filters>
            <SearchField
              label="Number, description, MPN"
              value={search.q ?? ""}
              onChange={(q) => change({ q: q || undefined })}
            />
            <div className={styles.choose}>
              <FilterSelect
                plain
                label="Category"
                any="All categories"
                value={search.category}
                options={categories.map((one) => [one.code, `${one.code} ${one.name}`])}
                onChange={choose}
              />
            </div>
            {organisations.length > 1 && (
              <FilterSelect
                plain
                label="Organisation"
                any="All organisations"
                value={search.organisation}
                options={organisations.map((one) => [one.id, one.name])}
                onChange={(organisation) => change({ organisation })}
              />
            )}
            <FilterSelect
              plain
              label="Status"
              any="Any status"
              value={search.status}
              options={optionsOf(partStatuses)}
              onChange={(status) => change({ status })}
            />
          </Filters>
          <ParameterFilters
            parameters={parameters}
            conditions={search.value ?? []}
            onChange={(value) => change({ value })}
          />
          {found.error ? (
            <ErrorText error={found.error} />
          ) : !found.data ? (
            <Loading />
          ) : (
            <>
              <Table
                fill
                label="Parts"
                columns={columnsFor(categories, category, parameters, several)}
                rows={found.data.items}
                rowKey={(part) => part.kpn}
                sort={search.sort || "kpn"}
                onSort={(sort) => change({ sort: sort === "kpn" ? undefined : sort })}
                busy={found.isPlaceholderData}
                empty={<Empty search={search} onClear={() => navigate({ search: {} })} />}
              />
              <Pager
                page={found.data.page}
                pageSize={found.data.page_size}
                total={found.data.total}
                one="part"
                onPage={(page) => navigate({ search: (before) => ({ ...before, page }) })}
              />
            </>
          )}
        </div>
      </div>
    </Page>
  );
}

function Categories({
  categories,
  chosen,
}: {
  categories: CategoryInfo[];
  chosen: string | undefined;
}) {
  const all = categories.reduce((sum, one) => sum + one.parts, 0);
  const entries = [{ code: "", name: "All parts", parts: all }, ...categories];
  return (
    <nav aria-label="Categories" className={styles.categories}>
      <ul>
        {entries.map((one) => (
          <li key={one.code}>
            <Link
              from="/parts"
              to="/parts"
              search={({ q, organisation, status }) => ({
                q,
                organisation,
                status,
                category: one.code || undefined,
              })}
              activeOptions={{ exact: true, explicitUndefined: true }}
              aria-current={(chosen ?? "") === one.code ? "true" : undefined}
            >
              {one.name}
              <span>{one.parts}</span>
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

function ParameterFilters({
  parameters,
  conditions,
  onChange,
}: {
  parameters: ParameterInfo[];
  conditions: string[];
  onChange: (conditions: string[] | undefined) => void;
}) {
  if (parameters.length === 0) return null;
  const known = new Map(conditions.map((one) => [one.slice(0, 36), one.slice(37)]));
  const change = (id: string, text: string | undefined) => {
    const next = new Map(known);
    if (text) next.set(id, text);
    else next.delete(id);
    onChange(next.size > 0 ? [...next].map(([key, value]) => `${key}:${value}`) : undefined);
  };
  return (
    <>
      <Filters>
        {parameters.map((one) =>
          one.kind === "choice" ? (
            <FilterSelect
              key={one.id}
              label={one.name}
              any="Any"
              value={known.get(one.id)}
              options={one.choices.map((choice) => [choice, choice])}
              onChange={(text) => change(one.id, text)}
            />
          ) : (
            <FilterText
              key={one.id}
              label={one.unit ? `${one.name} (${one.unit})` : one.name}
              value={known.get(one.id) ?? ""}
              onChange={(text) => change(one.id, text.trim())}
            />
          ),
        )}
      </Filters>
      {parameters.some((one) => one.kind === "number") && (
        <p className={styles.hint}>
          For numbers, enter a value (4k7), a range (1k..10k) or a limit (&lt;=1).
        </p>
      )}
    </>
  );
}

function columnsFor(
  categories: CategoryInfo[],
  category: CategoryInfo | undefined,
  parameters: ParameterInfo[],
  several: boolean,
) {
  const names = new Map(categories.map((one) => [one.code, one.name]));
  const columns: (Column<PartRow> | false)[] = [
    {
      key: "kpn",
      header: "Part number",
      main: true,
      tight: true,
      sortable: true,
      cell: (part) => <PartLink kpn={part.kpn} />,
    },
    {
      key: "description",
      header: "Description",
      sortable: true,
      cell: (part) => part.description,
    },
    ...parameters.map(
      (one): Column<PartRow> => ({
        key: one.id,
        header: one.name,
        sortable: true,
        numeric: one.kind === "number",
        tight: one.kind === "number",
        cell: (part) => part.values[one.id],
      }),
    ),
    !category && {
      key: "category",
      header: "Category",
      cell: (part) => names.get(part.category),
    },
    several && {
      key: "organisation",
      header: "Organisation",
      cell: (part) => part.organisation.name,
    },
    { key: "status", header: "Status", cell: (part) => <PartStatusText part={part} /> },
  ];
  return columns;
}

function PartStatusText({ part }: { part: PartRow }) {
  const change = part.open_state === "in_review" ? "Change in review" : "Has a draft";
  if (part.do_not_use) {
    return (
      <Status tone="bad">
        Do not use
        {part.replaced_by && (
          <>
            , replaced by <PartLink kpn={part.replaced_by} />
          </>
        )}
      </Status>
    );
  }
  if (part.discarded) return <StateStatus state="discarded" />;
  if (!part.approved) {
    return part.open_state === "in_review" ? (
      <Status tone="wait">In review</Status>
    ) : (
      <Status tone="none">Not approved</Status>
    );
  }
  return (
    <Status tone="good">
      Approved
      {part.open_state && <Sub>{change}</Sub>}
    </Status>
  );
}

function Empty({ search, onClear }: { search: PartSearch; onClear: () => void }) {
  if (Object.values(search).every((value) => value === undefined)) return "There are no parts yet.";
  return (
    <>
      No part matches.{" "}
      <Button look="text" onClick={onClear}>
        Remove all filters
      </Button>
    </>
  );
}
