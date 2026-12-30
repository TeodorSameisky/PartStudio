import { CSPProvider } from "@base-ui/react/csp-provider";
import { Dialog } from "@base-ui/react/dialog";
import { Tooltip } from "@base-ui/react/tooltip";
import { useQuery } from "@tanstack/react-query";
import { Link, Outlet, useLocation } from "@tanstack/react-router";
import {
  CircuitBoard,
  Cpu,
  DraftingCompass,
  Inbox,
  type LucideIcon,
  Menu,
  MessageSquareWarning,
  Package,
  Search,
  Settings,
  Tag,
  Wrench,
} from "lucide-react";
import { type ReactNode, Suspense, useEffect, useState } from "react";
import { csrfToken } from "@/api";
import { adminTabs } from "@/features/admin/tabs";
import { reviewQueries } from "@/features/reviews/queries";
import { Hint, IconButton } from "@/ui/Button";
import { Notices } from "@/ui/Notices";
import { Avatar } from "@/ui/People";
import { PendingPage } from "./ErrorPage";
import { issueAddress } from "./issue";
import { SearchDialog } from "./SearchDialog";
import styles from "./Shell.module.css";
import { SignOut } from "./SignOut";
import { useMay, useSession } from "./session";

/** The frame around every page: navigation, search and the place where pages appear. */
export function Shell() {
  const [searching, setSearching] = useState(false);

  useEffect(() => {
    const open = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSearching(true);
      }
    };
    window.addEventListener("keydown", open);
    return () => window.removeEventListener("keydown", open);
  }, []);

  const search = () => setSearching(true);
  return (
    // The content policy of the server does not allow styles inside the page.
    <CSPProvider disableStyleElements>
      <Tooltip.Provider delay={400}>
        <a href="#content" className={styles.skip}>
          Skip to content
        </a>
        <NarrowBar onSearch={search} />
        <div className={styles.layout}>
          <header className={styles.fixed}>
            <Navigation onSearch={search} />
          </header>
          <Suspense fallback={<PendingPage />}>
            <Outlet />
          </Suspense>
        </div>
        <SearchDialog open={searching} onClose={() => setSearching(false)} />
        <Notices />
      </Tooltip.Provider>
    </CSPProvider>
  );
}

/** On small windows the navigation slides in from the side. */
function NarrowBar({ onSearch }: { onSearch: () => void }) {
  const [open, setOpen] = useState(false);
  const address = useLocation({ select: (location) => location.pathname });
  // biome-ignore lint/correctness/useExhaustiveDependencies: another page closes the menu
  useEffect(() => setOpen(false), [address]);

  return (
    <header className={styles.top}>
      <Dialog.Root open={open} onOpenChange={setOpen}>
        <Dialog.Trigger render={<IconButton icon={Menu} label="Menu" />} />
        <Dialog.Portal>
          <Dialog.Backdrop className={styles.backdrop} />
          <Dialog.Popup className={styles.drawer} aria-label="Menu">
            <Navigation
              onSearch={() => {
                setOpen(false);
                onSearch();
              }}
            />
          </Dialog.Popup>
        </Dialog.Portal>
      </Dialog.Root>
      <Link to="/" className={styles.brand}>
        PartStudio
      </Link>
      <IconButton icon={Search} label="Search" onClick={onSearch} />
    </header>
  );
}

function Navigation({ onSearch }: { onSearch: () => void }) {
  const session = useSession();
  const may = useMay();
  const library = may("part.view");
  const products = may("product.view");
  const administration = adminTabs(session).length > 0;

  return (
    <div className={styles.side}>
      <Link to="/" className={styles.brand}>
        PartStudio
      </Link>
      <nav aria-label="Main">
        {(library || products) && (
          <Group>
            <li>
              <button
                type="button"
                className={styles.entry}
                aria-haspopup="dialog"
                aria-keyshortcuts="Control+K"
                onClick={onSearch}
              >
                <Search size={16} aria-hidden />
                Search
                <kbd aria-hidden>Ctrl K</kbd>
              </button>
            </li>
            <Entry to="/reviews" icon={Inbox} after={<WaitingReviews />}>
              Reviews
            </Entry>
          </Group>
        )}
        {library && (
          <Group title="Library">
            <Entry to="/parts" icon={Cpu}>
              Parts
            </Entry>
            <Entry to="/mpns" also={["/manufacturers"]} icon={Tag}>
              MPNs
            </Entry>
            <Entry to="/library" icon={DraftingCompass}>
              CAD data
            </Entry>
            <Entry to="/sustaining" also={["/price-lists", "/offers"]} icon={Wrench}>
              Sustaining
            </Entry>
          </Group>
        )}
        {products && (
          <Group title="Hardware">
            <Entry to="/products" icon={Package}>
              Products
            </Entry>
            <Entry to="/pcbs" also={["/pcb-revisions"]} icon={CircuitBoard}>
              PCBs
            </Entry>
          </Group>
        )}
        {administration && (
          <Group title="Settings">
            <Entry to="/admin" icon={Settings}>
              Administration
            </Entry>
          </Group>
        )}
      </nav>
      <div className={styles.foot}>
        <Hint text="On GitHub, where everybody can read it">
          <a
            className={styles.entry}
            href={issueAddress(session.commit)}
            target="_blank"
            rel="noreferrer"
          >
            <MessageSquareWarning size={16} aria-hidden />
            Report an issue
            <span className="visually-hidden"> on GitHub</span>
          </a>
        </Hint>
        <div className={styles.who}>
          <Link to="/account">
            <Avatar person={session.person} />
            <span>{session.person.name}</span>
          </Link>
          <SignOut token={csrfToken()} />
        </div>
      </div>
    </div>
  );
}

function Group({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <div className={styles.group}>
      {title && <h2>{title}</h2>}
      <ul>{children}</ul>
    </div>
  );
}

function Entry({
  to,
  also = [],
  icon: Icon,
  after,
  children,
}: {
  to: string;
  /** Other addresses that belong to it. */
  also?: string[];
  icon: LucideIcon;
  after?: ReactNode;
  children: ReactNode;
}) {
  const address = useLocation({ select: (location) => location.pathname });
  const inside = [to, ...also].some((area) => `${address}/`.startsWith(`${area}/`));
  return (
    <li>
      <Link to={to} className={styles.entry} aria-current={inside ? "true" : undefined}>
        <Icon size={16} aria-hidden />
        {children}
        {after}
      </Link>
    </li>
  );
}

function WaitingReviews() {
  const { data } = useQuery(reviewQueries.count());
  if (!data?.waiting) return null;
  return (
    <span className={styles.number}>
      {data.waiting}
      <span className="visually-hidden"> waiting for you</span>
    </span>
  );
}
