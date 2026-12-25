import { Link } from "@tanstack/react-router";
import { type ReactNode, useState } from "react";
import type { CostChoice, CostRow, PartsCost, PriceSource, UnitsTotal } from "@/api";
import { useMay } from "@/app/session";
import { BomPart, lineKey, MpnLink, Sub } from "@/features/shared/Names";
import { count, formatMoney, formatNumber, listed } from "@/format";
import { priceSources } from "@/labels";
import { Muted } from "@/ui/Feedback";
import { CheckField, CheckRow, Filters, FilterText, optionsOf } from "@/ui/Field";
import { Section } from "@/ui/Page";
import { Status } from "@/ui/Status";
import { type Column, Table } from "@/ui/Table";
import styles from "./Prices.module.css";
import type { CostSearch } from "./queries";

const allSources = Object.keys(priceSources) as PriceSource[];
export const USUAL_UNITS = 100;
const MOST_UNITS = 1_000_000;

/** For how many units, and with which prices. All sources count until somebody leaves one out. */
export function CostFilters({
  search,
  onChange,
}: {
  search: CostSearch;
  onChange: (search: CostSearch) => void;
}) {
  const chosen = search.source ?? allSources;
  const [wrong, setWrong] = useState(false);
  const setUnits = (text: string) => {
    const units = Number(text.replace(/[\s,]/g, ""));
    const fits = Number.isInteger(units) && units >= 1 && units <= MOST_UNITS;
    setWrong(!fits);
    if (fits) onChange({ ...search, units: units === USUAL_UNITS ? undefined : units });
  };
  const toggle = (source: PriceSource, on: boolean) => {
    const next = allSources.filter((one) => (one === source ? on : chosen.includes(one)));
    onChange({ ...search, source: next.length === allSources.length ? undefined : next });
  };
  return (
    <>
      <Filters>
        <FilterText
          label="Quantity"
          value={String(search.units ?? USUAL_UNITS)}
          onChange={setUnits}
        />
        <CheckRow label="Prices to use">
          {optionsOf(priceSources).map(([source, text]) => (
            <CheckField
              key={source}
              name={source}
              label={text}
              value={chosen.includes(source)}
              // Without any prices there would be nothing to calculate.
              disabled={chosen.length === 1 && chosen.includes(source)}
              onChange={(on) => toggle(source, on)}
            />
          ))}
        </CheckRow>
      </Filters>
      {wrong && (
        <p role="alert">
          <Status tone="bad">
            Enter a whole quantity from 1 to {formatNumber(MOST_UNITS)}. The costs below are for{" "}
            {formatNumber(search.units ?? USUAL_UNITS)}.
          </Status>
        </p>
      )}
    </>
  );
}

/** What the parts cost in total and line by line. "children" stands between the two. */
export function PartsCostView({ cost, children }: { cost: PartsCost; children?: ReactNode }) {
  const [sort, setSort] = useState("");
  if (cost.lines.length === 0) return <p>There is no BOM to calculate yet.</p>;
  const { currency, units } = cost;
  return (
    <>
      <Section title="Parts">
        <Table
          label="Cost of the parts"
          columns={totalColumns(cost)}
          rows={cost.totals}
          rowKey={(total) => String(total.units)}
        />
        <CostNotes cost={cost} />
      </Section>
      {children}
      <Section title={`Lines for ${formatNumber(units)}`}>
        <Table
          label={`Lines for ${formatNumber(units)}`}
          columns={lineColumns(currency)}
          rows={sorted(cost.lines, sort)}
          rowKey={lineKey}
          sort={sort}
          onSort={setSort}
        />
      </Section>
    </>
  );
}

function sorted(lines: CostRow[], sort: string): CostRow[] {
  if (!sort) return lines;
  const total = (line: CostRow) => Number(line.choices[0]?.total ?? 0);
  const order = sort === "total" ? 1 : -1;
  return lines.toSorted((one, other) => order * (total(one) - total(other)));
}

function totalColumns(cost: PartsCost): Column<UnitsTotal>[] {
  const strong = (total: UnitsTotal, text: string) =>
    total.units === cost.units ? <strong>{text}</strong> : text;
  return [
    {
      key: "units",
      header: "Quantity",
      main: true,
      cell: (total) => strong(total, formatNumber(total.units)),
    },
    {
      key: "each",
      header: "Parts for one",
      numeric: true,
      cell: (total) => strong(total, formatMoney(total.each, cost.currency)),
    },
    {
      key: "total",
      header: "Parts in total",
      numeric: true,
      cell: (total) => strong(total, formatMoney(total.total, cost.currency)),
    },
    {
      key: "missing",
      header: "Lines without a price",
      numeric: true,
      cell: (total) => (total.missing > 0 ? total.missing : <Muted>None</Muted>),
    },
  ];
}

function CostNotes({ cost }: { cost: PartsCost }) {
  const may = useMay();
  const missing = cost.lines.filter((line) => line.choices.length === 0).length;
  return (
    <div className={styles.notes}>
      {missing > 0 && (
        <Status tone="wait">
          The real cost is higher, because {count(missing, "line has", "lines have")} no price.
        </Status>
      )}
      {cost.expired > 0 && (
        <Status tone="wait">
          {count(cost.expired, "line uses", "lines use")} an expired offer.
        </Status>
      )}
      {cost.without_rate.length > 0 && (
        <Status tone="wait">
          Prices in {listed(cost.without_rate)} are left out, because there is no exchange rate.{" "}
          {may("price.manage") && <Link to="/admin/exchange-rates">Exchange rates</Link>}
        </Status>
      )}
      <p>
        <Muted>
          Only parts. Bare PCBs, assembly and testing are not included. If a supplier’s minimum or
          next price step is cheaper overall, the larger quantity counts.
        </Muted>
      </p>
    </div>
  );
}

function lineColumns(currency: string): Column<CostRow>[] {
  return [
    {
      key: "part",
      header: "Part number",
      main: true,
      cell: (line) => <BomPart line={line} />,
    },
    { key: "need", header: "Needed", numeric: true, cell: (line) => formatNumber(line.need) },
    {
      key: "source",
      header: "Price from",
      cell: ({ choices: [best, ...others] }) =>
        best ? (
          <>
            <Source choice={best} />
            {others.length > 0 && (
              <details className={styles.more}>
                <summary>{count(others.length, "other price")}</summary>
                {others.map((choice) => (
                  <div key={keyOf(choice)} className={styles.other}>
                    <Source choice={choice} />
                    <Muted>
                      {formatMoney(choice.price, currency)} each,{" "}
                      {formatMoney(choice.total, currency)} in total
                    </Muted>
                  </div>
                ))}
              </details>
            )}
          </>
        ) : (
          <Status tone="wait">No price</Status>
        ),
    },
    {
      key: "price",
      header: "Price for one",
      numeric: true,
      cell: ({ choices: [best] }) => best && formatMoney(best.price, currency),
    },
    {
      key: "total",
      header: "Total",
      numeric: true,
      sortable: true,
      cell: ({ choices: [best] }) =>
        best && (
          <>
            {formatMoney(best.total, currency)}
            {Number(best.left_over) > 0 && <Sub>{formatNumber(best.left_over)} left over</Sub>}
          </>
        ),
    },
  ];
}

const sourceNames: Record<PriceSource, string> = {
  offer: "Offer",
  ems: "EMS price",
  distributor: "Distributor",
};

function keyOf(choice: CostChoice): string {
  return `${choice.source} ${choice.supplier} ${choice.offer} ${choice.mpn?.id} ${choice.amount}`;
}

function Source({ choice }: { choice: CostChoice }) {
  return (
    <div>
      {choice.offer ? (
        <Link to="/offers/$id" params={{ id: choice.offer }}>
          {choice.supplier}
        </Link>
      ) : (
        choice.supplier
      )}
      <Sub>
        {sourceNames[choice.source]}
        {choice.mpn && (
          <>
            {" for "}
            <MpnLink mpn={choice.mpn} />
          </>
        )}
      </Sub>
      {choice.expired && <Status tone="wait">Expired</Status>}
    </div>
  );
}
