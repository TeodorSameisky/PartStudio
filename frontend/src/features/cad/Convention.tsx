/** What the KiCad Library Convention says about a symbol or a footprint. */
import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import type { ItemVersionInfo, KlcFinding } from "@/api";
import { Loaded } from "@/ui/Feedback";
import { Section } from "@/ui/Page";
import { Status } from "@/ui/Status";
import { useSeen } from "@/ui/seen";
import styles from "./Cad.module.css";
import { useMarker } from "./Drawing";
import { cadQueries } from "./queries";

const NAME = "KiCad Library Convention";
const MOST = 5; // lines that are always there

/** Below the drawing of something new, for whoever draws or approves it. */
export function Convention({ item, lazy = false }: { item: ItemVersionInfo; lazy?: boolean }) {
  const [place, seen] = useSeen<HTMLDivElement>(lazy);
  const query = useQuery({ ...cadQueries.klc(item), enabled: seen });
  return (
    <div ref={place} className={styles.convention}>
      {seen && (
        <Loaded query={query}>
          {(found) =>
            found.length === 0 ? (
              <Status tone="good">Follows the {NAME}</Status>
            ) : (
              <Rules item={item} found={found} title={NAME} />
            )
          }
        </Loaded>
      )}
    </div>
  );
}

/** The same on the page of a symbol or footprint. */
export function ConventionSection({ item }: { item: ItemVersionInfo }) {
  const query = useQuery(cadQueries.klc(item));
  return (
    <Section title={NAME}>
      <Loaded query={query}>
        {(found) =>
          found.length === 0 ? (
            <Status tone="good">Nothing to correct</Status>
          ) : (
            <Rules item={item} found={found} />
          )
        }
      </Loaded>
    </Section>
  );
}

/** The rules come first, then what the convention only recommends. */
function Rules({
  item,
  found,
  title,
}: {
  item: ItemVersionInfo;
  found: KlcFinding[];
  title?: string;
}) {
  const rules = found.filter(({ must }) => must);
  const advice = found.filter(({ must }) => !must);
  const recommended = "Recommendations";
  return (
    <>
      <Lines item={item} found={rules} title={title} />
      <Lines
        item={item}
        found={advice}
        title={rules.length > 0 || !title ? recommended : `${recommended} of the ${title}`}
      />
    </>
  );
}

function Lines({
  item,
  found,
  title,
}: {
  item: ItemVersionInfo;
  found: KlcFinding[];
  title: ReactNode;
}) {
  const marker = useMarker(item);
  if (found.length === 0) return null;
  const list = (some: KlcFinding[]) => (
    <ul className={styles.findings}>
      {some.map(({ rule, link, text, must, numbers }) => (
        <li key={`${rule} ${text}`} {...marker(numbers)}>
          <Status tone={must ? "wait" : "none"}>
            <a href={link} target="_blank" rel="noreferrer">
              {rule}
            </a>{" "}
            {text}
          </Status>
        </li>
      ))}
    </ul>
  );
  // One line more is no longer than the button for it.
  const shown = found.length > MOST + 1 ? MOST : found.length;
  return (
    <>
      {title && <span className={styles.title}>{title}</span>}
      {list(found.slice(0, shown))}
      {found.length > shown && (
        <details className={styles.more}>
          <summary>{found.length - shown} more</summary>
          {list(found.slice(shown))}
        </details>
      )}
    </>
  );
}
