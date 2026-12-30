import { Tabs as Base } from "@base-ui/react/tabs";
import type { ReactNode } from "react";
import styles from "./Tabs.module.css";

/** Links to the pages of one thing. */
export function PageTabs({ label, children }: { label: string; children: ReactNode }) {
  return (
    <nav aria-label={label} className={styles.tabs}>
      {children}
    </nav>
  );
}

interface Tab {
  key: string;
  name: ReactNode;
  content: ReactNode;
}

/**
 * Changes between contents that have no address of their own. Whoever comes back to one finds in
 * it what they have typed and opened.
 */
export function Tabs({ label, tabs }: { label: string; tabs: [Tab, ...Tab[]] }) {
  return (
    <Base.Root className={styles.all} defaultValue={tabs[0].key}>
      <Base.List activateOnFocus aria-label={label} className={styles.tabs}>
        {tabs.map(({ key, name }) => (
          <Base.Tab key={key} value={key}>
            {name}
          </Base.Tab>
        ))}
      </Base.List>
      {tabs.map(({ key, content }) => (
        <Base.Panel key={key} value={key} keepMounted className={styles.content}>
          {content}
        </Base.Panel>
      ))}
    </Base.Root>
  );
}
