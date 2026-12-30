import { Fragment, type ReactNode } from "react";
import { classes } from "./classes";
import styles from "./Page.module.css";
import { PageTabs } from "./Tabs";

interface PageProps {
  /** The name of the thing or list the page is about. */
  title: string;
  /** The name for the browser tab, where the title alone would not be clear. */
  tab?: string;
  /** Links to the pages above this one. */
  trail?: ReactNode[];
  /** One line that says what it is. */
  lead?: ReactNode;
  /** Status and other short facts below the title. */
  meta?: ReactNode;
  /** Icons and buttons on the right of the title. */
  tools?: ReactNode;
  tabs?: ReactNode;
  /** "narrow" for forms, "wide" for large tables, "fill" for a table that scrolls by itself. */
  size?: "narrow" | "wide" | "fill";
  children?: ReactNode;
}

/** The frame of every page, so that names, states and actions are always in the same place. */
export function Page({ title, tab, trail, lead, meta, tools, tabs, size, children }: PageProps) {
  return (
    <main id="content" className={classes(styles.page, size && styles[size])}>
      <title>{`${tab ?? title} · PartStudio`}</title>
      <header className={styles.head}>
        <div className={styles.names}>
          {trail && (
            <nav aria-label="Breadcrumb" className={styles.trail}>
              {trail.map((step, index) => (
                // biome-ignore lint/suspicious/noArrayIndexKey: the steps never change places
                <Fragment key={index}>
                  {index > 0 && <span aria-hidden> / </span>}
                  {step}
                </Fragment>
              ))}
            </nav>
          )}
          <h1 tabIndex={-1}>{title}</h1>
          {lead && <p className={styles.lead}>{lead}</p>}
          {meta && <div className={styles.meta}>{meta}</div>}
        </div>
        {tools && <div className={styles.tools}>{tools}</div>}
      </header>
      {tabs && (
        <div className={styles.tabs}>
          <PageTabs label={title}>{tabs}</PageTabs>
        </div>
      )}
      {children}
    </main>
  );
}

/**
 * Content with something beside it where the window is wide enough. In a small window the facts
 * about a thing come before its content, and a decision comes after what it is about.
 */
export function Columns({
  facts,
  decision,
  children,
}: {
  facts?: ReactNode;
  decision?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className={styles.columns}>
      {facts && <aside className={styles.aside}>{facts}</aside>}
      <div className={styles.content}>{children}</div>
      {decision && <aside className={classes(styles.aside, styles.sticky)}>{decision}</aside>}
    </div>
  );
}

export function Section({
  title,
  tools,
  note,
  children,
}: {
  title: string;
  tools?: ReactNode;
  note?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <section className={styles.section}>
      <div className={styles.sectionHead}>
        <h2>{title}</h2>
        {tools && <div className={styles.tools}>{tools}</div>}
      </div>
      {note && <p className={styles.note}>{note}</p>}
      {children}
    </section>
  );
}

/** Names and values below each other. */
export function Facts({ children }: { children: ReactNode }) {
  return <dl className={styles.facts}>{children}</dl>;
}

export function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{children}</dd>
    </div>
  );
}

/** Something about the whole page that people should know before they read on. */
export function Banner({ children, tools }: { children: ReactNode; tools?: ReactNode }) {
  return (
    <div className={styles.banner}>
      <div>{children}</div>
      {tools && <div className={styles.tools}>{tools}</div>}
    </div>
  );
}
