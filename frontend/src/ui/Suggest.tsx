import { Autocomplete } from "@base-ui/react/autocomplete";
import { type ReactNode, useState } from "react";
import { classes } from "./classes";
import type { Bound } from "./Field";
import { FieldFrame } from "./Field";
import styles from "./Suggest.module.css";

interface SuggestProps<Item> extends Bound<string> {
  label: string;
  hint?: ReactNode;
  optional?: boolean;
  placeholder?: string;
  autoFocus?: boolean;
  /**
   * What somebody typed to find something. It is empty as long as nobody did, also if the field
   * has a value, so that the list then offers everything.
   */
  onSearch: (text: string) => void;
  /** Nothing as long as the answer to what was typed is on its way. */
  items: readonly Item[] | undefined;
  itemKey: (item: Item) => string;
  /** What stands in the field after an item was chosen. */
  itemText: (item: Item) => string;
  /** How an item looks in the list, where its text is not enough. */
  show?: (item: Item) => ReactNode;
  onPick?: (item: Item) => void;
  /** Said above the list, for example why it is empty. */
  note?: string | undefined;
}

/** A text field that suggests known things on a click and while typing. Other text is possible. */
export function Suggest<Item>({
  label,
  hint,
  optional,
  error,
  name,
  value,
  onChange,
  placeholder,
  autoFocus,
  onSearch,
  items,
  itemKey,
  itemText,
  show = itemText,
  onPick,
  note,
}: SuggestProps<Item>) {
  const [wanted, setWanted] = useState(false);
  // The last answer stays until the next one is there. Otherwise the list would come and go.
  const [last, setLast] = useState<{ items: readonly Item[]; note?: string | undefined }>({
    items: [],
  });
  if (items && (items !== last.items || note !== last.note)) setLast({ items, note });
  const busy = !items;
  const something = last.items.length > 0 || Boolean(last.note);
  return (
    <FieldFrame label={label} hint={hint} optional={optional ?? false} error={error}>
      {(frame) => (
        <Autocomplete.Root
          items={last.items as Item[]}
          value={value}
          onValueChange={(text, details) => {
            // Escape closes the list or the window around it, but keeps what was typed.
            if (details.reason === "escape-key") return details.allowPropagation();
            onChange(text);
            onSearch(details.reason === "item-press" ? "" : text.trim());
          }}
          openOnInputClick
          // An open list hides the rest of the page from screen readers, so it is never empty.
          open={wanted && something}
          onOpenChange={setWanted}
          // The server has already chosen what fits.
          filter={null}
          itemToStringValue={itemText}
        >
          <Autocomplete.Input
            {...frame}
            name={name}
            placeholder={placeholder}
            autoFocus={autoFocus}
            spellCheck={false}
            onBlur={() => {
              // Nothing was open that could close, so suggestions that come later stay away.
              if (!something) setWanted(false);
            }}
          />
          <Autocomplete.Portal>
            <Autocomplete.Positioner className={styles.layer} sideOffset={4} align="start">
              <Autocomplete.Popup className={styles.popup}>
                <Autocomplete.Status className={styles.status}>{last.note}</Autocomplete.Status>
                <Autocomplete.List className={classes(busy && styles.busy)} aria-busy={busy}>
                  {(item: Item) => (
                    <Autocomplete.Item
                      key={itemKey(item)}
                      value={item}
                      // Who types fast must not get what was found for an earlier text.
                      disabled={busy}
                      className={styles.item}
                      onClick={() => onPick?.(item)}
                    >
                      {show(item)}
                    </Autocomplete.Item>
                  )}
                </Autocomplete.List>
              </Autocomplete.Popup>
            </Autocomplete.Positioner>
          </Autocomplete.Portal>
        </Autocomplete.Root>
      )}
    </FieldFrame>
  );
}
