import { Autocomplete } from "@base-ui/react/autocomplete";
import { Dialog } from "@base-ui/react/dialog";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useNavigate, useRouter } from "@tanstack/react-router";
import { Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { SearchArea } from "@/api";
import { areaNames, searchQuery } from "@/features/search/queries";
import styles from "./SearchDialog.module.css";

interface Hit {
  key: string;
  name: string;
  about: string;
  link: string;
}

/**
 * Finds parts, MPNs, CAD data, products and PCBs from every page. Enter opens the marked one, which
 * is the first as long as nobody marks another.
 */
export function SearchDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Dialog.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <Dialog.Portal>
        <Dialog.Backdrop className={styles.backdrop} />
        <Dialog.Popup className={styles.popup} aria-label="Search">
          <Finder onClose={onClose} />
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function Finder({ onClose }: { onClose: () => void }) {
  const [typed, setTyped] = useState("");
  const wanted = typed.trim();
  // Enter came before the answer, as it does when somebody types fast or scans a label.
  const [entered, setEntered] = useState(false);
  const marked = useRef(false); // by somebody, with the arrow keys
  const navigate = useNavigate();
  const router = useRouter();
  const { data, error, isFetching, isPending, isPlaceholderData } = useQuery({
    ...searchQuery(wanted, 5),
    enabled: wanted.length > 0,
    placeholderData: keepPreviousData,
  });
  const answered = !isPending && !isPlaceholderData;

  const found = wanted && data ? data.areas.filter((area) => area.items.length > 0) : [];
  // What must be meant comes first, so that Enter opens it.
  const meant = (area: SearchArea) => area.items[0]?.link === data?.only;
  found.sort((one, other) => Number(meant(other)) - Number(meant(one)));
  const groups = found.map((area) => ({
    label: areaNames[area.area],
    items: area.items.map((item): Hit => ({ ...item, key: `${area.area} ${item.key}` })),
  }));
  if (found.length > 0) {
    const all = { key: "all", name: "Show all results", about: "", link: "" };
    groups.push({ label: "", items: [all] });
  }

  const go = (hit: Hit) => {
    onClose();
    if (hit.link) router.history.push(hit.link);
    else navigate({ to: "/search", search: { q: wanted } });
  };

  useEffect(() => {
    if (!entered || !answered) return;
    setEntered(false);
    const first = groups[0]?.items[0];
    if (first) go(first);
  });

  const status = error
    ? error.message
    : wanted && data && !isFetching && found.length === 0
      ? `Nothing found for “${wanted}”.`
      : null;

  return (
    <Autocomplete.Root
      inline
      open
      items={groups}
      value={typed}
      onValueChange={(text, { reason }) => {
        if (reason === "item-press") return;
        setTyped(text);
        setEntered(false);
        marked.current = false;
      }}
      onItemHighlighted={(_, { reason }) => {
        marked.current = reason === "keyboard";
      }}
      filter={null}
      autoHighlight="always"
      keepHighlight
      itemToStringValue={(hit: Hit) => hit.name}
    >
      <div className={styles.field}>
        <Search size={16} aria-hidden />
        <Autocomplete.Input
          aria-label="Search parts, MPNs, CAD data, products and PCBs"
          placeholder="Part number, MPN, value, product…"
          spellCheck={false}
          onKeyDown={(event) => {
            if (event.key !== "Enter" || answered || marked.current) return;
            event.preventBaseUIHandler(); // it would open what was found for an earlier text
            setEntered(true);
          }}
        />
      </div>
      <Autocomplete.Status className={styles.status}>{status}</Autocomplete.Status>
      <Autocomplete.List className={styles.list}>
        {(group: (typeof groups)[number]) => (
          <Autocomplete.Group key={group.label} items={group.items}>
            {group.label && (
              <Autocomplete.GroupLabel className={styles.label}>
                {group.label}
              </Autocomplete.GroupLabel>
            )}
            <Autocomplete.Collection>
              {(hit: Hit) => (
                <Autocomplete.Item
                  key={hit.key}
                  value={hit}
                  className={styles.item}
                  onClick={() => go(hit)}
                >
                  <b>{hit.name}</b>
                  <span>{hit.about}</span>
                </Autocomplete.Item>
              )}
            </Autocomplete.Collection>
          </Autocomplete.Group>
        )}
      </Autocomplete.List>
    </Autocomplete.Root>
  );
}
