/** Who changed what and when, for one item or for the whole system. */
import { keepPreviousData, type UseQueryOptions, useQuery } from "@tanstack/react-query";
import { Link, useLocation } from "@tanstack/react-router";
import { Fragment } from "react";
import type { AuditChange, AuditEntry } from "@/api";
import { count, formatClock, formatDayName, isoDay } from "@/format";
import { Loaded } from "@/ui/Feedback";
import { Pager } from "@/ui/Pager";
import { Person } from "@/ui/People";
import styles from "./History.module.css";

interface AuditPage {
  items: AuditEntry[];
  total: number;
  page: number;
  page_size: number;
}

export function History<Key extends readonly unknown[]>({
  query,
  onPage,
  of,
  level = 2,
  empty = "Nothing has happened yet.",
}: {
  query: UseQueryOptions<AuditPage, Error, AuditPage, Key>;
  onPage: (page: number) => void;
  /** The item that the page is about. Changes of everything else say what they are about. */
  of?: string;
  /** Of the headings for the days. Below the title of a section it is 3. */
  level?: 2 | 3;
  empty?: string;
}) {
  const found = useQuery({ ...query, placeholderData: keepPreviousData });
  return (
    <Loaded query={found}>
      {(data) =>
        data.total === 0 ? (
          <p>{empty}</p>
        ) : (
          <>
            <Days entries={data.items} of={of} heading={`h${level}`} />
            <Pager
              page={data.page}
              pageSize={data.page_size}
              total={data.total}
              one="change"
              onPage={onPage}
            />
          </>
        )
      }
    </Loaded>
  );
}

function Days({
  entries,
  of,
  heading: Heading,
}: {
  entries: AuditEntry[];
  of: string | undefined;
  heading: "h2" | "h3";
}) {
  const days = Map.groupBy(entries, (entry) => isoDay(new Date(entry.at)));
  return [...days].map(([day, list]) => (
    <section key={day}>
      <Heading className={styles.day}>{formatDayName(day)}</Heading>
      <ol>
        {list.map((entry) => (
          <Entry key={entry.id} entry={entry} named={entry.item !== of} />
        ))}
      </ol>
    </section>
  ));
}

function Entry({ entry, named }: { entry: AuditEntry; named: boolean }) {
  const here = useLocation({ select: (location) => location.pathname });
  // On the page of an item, a link to the same item leads nowhere.
  const link = entry.link && !here.startsWith(entry.link) ? entry.link : null;
  return (
    <li className={styles.entry}>
      <time dateTime={entry.at} className={styles.time}>
        {formatClock(entry.at)}
      </time>
      <span>
        {entry.person ? <Person person={entry.person} /> : entry.person_name || "PartStudio"}
        {entry.via && <span className={styles.via}>via {entry.via}</span>}
      </span>
      <div>
        {entry.action}
        {named && (
          <>
            {": "}
            {link ? <Link to={link}>{entry.item}</Link> : entry.item}
          </>
        )}
        {entry.reason && <p className={styles.reason}>{entry.reason}</p>}
        <Changes entry={entry} />
      </div>
    </li>
  );
}

const FEW = 3;

/** Everything about a new item is new, so many values wait until somebody asks for them. */
function Changes({ entry }: { entry: AuditEntry }) {
  if (entry.changes.length === 0) return null;
  const rows = <ChangeRows changes={entry.changes} />;
  if (!entry.is_new || entry.changes.length <= FEW) return rows;
  return (
    <details>
      <summary>{count(entry.changes.length, "value")}</summary>
      {rows}
    </details>
  );
}

function ChangeRows({ changes }: { changes: AuditChange[] }) {
  return (
    <dl className={styles.changes}>
      {changes.map((change) => (
        <div key={change.name}>
          <dt>{change.name}</dt>
          <dd>
            {change.before && (
              <Fragment>
                {change.before}
                <span className={styles.arrow}>{change.after ? " → " : " → removed"}</span>
              </Fragment>
            )}
            {change.after}
          </dd>
        </div>
      ))}
    </dl>
  );
}
