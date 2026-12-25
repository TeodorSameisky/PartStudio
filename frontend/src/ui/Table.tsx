import { ArrowUp } from "lucide-react";
import type { ReactNode } from "react";
import { classes } from "./classes";
import styles from "./Table.module.css";

export interface Column<Row> {
  key: string;
  header: string;
  cell: (row: Row) => ReactNode;
  /** Names the row. Screen readers repeat it, and it is the first thing people look for. */
  main?: boolean;
  /** Numbers stand on the right, below each other. */
  numeric?: boolean;
  /** Stays on one line. */
  tight?: boolean;
  /** Buttons at the end of the row. Their column needs no visible name. */
  actions?: boolean;
  /** The table can be sorted by it. */
  sortable?: boolean;
}

/** The key of a column, with a minus in front when it is sorted downwards. */
export type Sort = string;

interface TableProps<Row> {
  /** What the table lists, for screen readers. */
  label: string;
  columns: readonly (Column<Row> | false)[];
  rows: readonly Row[];
  rowKey: (row: Row) => string;
  /** Shown instead of a table without rows. */
  empty?: ReactNode;
  sort?: Sort;
  onSort?: (sort: Sort) => void;
  /** Newer rows are on their way. */
  busy?: boolean;
  /** Fills the page and scrolls by itself, for lists of any length. */
  fill?: boolean;
  /** Has many rows but scrolls with the page. Its header stays in sight. */
  long?: boolean;
  /** Pictures in a row look better in its middle. */
  middle?: boolean;
}

export function Table<Row>({
  label,
  columns,
  rows,
  rowKey,
  empty = "Nothing here yet.",
  sort = "",
  onSort,
  busy = false,
  fill = false,
  long = false,
  middle = false,
}: TableProps<Row>) {
  if (rows.length === 0) return <p className={styles.empty}>{empty}</p>;
  const shown = columns.filter((column) => column !== false);
  const down = sort.startsWith("-");
  const sortedBy = down ? sort.slice(1) : sort;
  const className = (column: Column<Row>) =>
    classes(
      column.numeric && styles.numeric,
      column.tight && styles.tight,
      column.actions && styles.end,
      middle && styles.middle,
    );

  return (
    // A region that scrolls must be reachable with the keyboard.
    <section
      className={classes(
        styles.region,
        fill && styles.fill,
        long && styles.long,
        busy && styles.busy,
      )}
      aria-label={label}
      aria-busy={busy}
      tabIndex={fill ? 0 : undefined}
      data-scroll-restoration-id={fill ? label : undefined}
    >
      <table className={classes(styles.table, !fill && styles.stack)}>
        <caption className="visually-hidden">{label}</caption>
        <thead>
          <tr>
            {shown.map((column) => {
              const sorted = sortedBy === column.key;
              return (
                <th
                  key={column.key}
                  scope="col"
                  className={className(column)}
                  aria-sort={sorted ? (down ? "descending" : "ascending") : undefined}
                >
                  {column.sortable && onSort ? (
                    <button
                      type="button"
                      className={styles.sort}
                      aria-description="Sortable"
                      onClick={() => onSort(sorted && !down ? `-${column.key}` : column.key)}
                    >
                      {column.header}
                      <ArrowUp size={12} aria-hidden />
                    </button>
                  ) : (
                    <span className={column.actions ? "visually-hidden" : undefined}>
                      {column.header}
                    </span>
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)}>
              {shown.map((column) =>
                column.main ? (
                  <th key={column.key} scope="row" className={className(column)}>
                    {column.cell(row)}
                  </th>
                ) : (
                  <td
                    key={column.key}
                    className={className(column)}
                    data-label={column.actions ? undefined : column.header}
                  >
                    {column.cell(row)}
                  </td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
