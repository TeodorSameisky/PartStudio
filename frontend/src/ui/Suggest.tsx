import { Autocomplete } from "@base-ui/react/autocomplete";
import type { ReactNode } from "react";
import type { Bound } from "./Field";
import { FieldFrame } from "./Field";
import styles from "./Suggest.module.css";

interface SuggestProps<Item> extends Bound<string> {
  label: string;
  hint?: ReactNode;
  optional?: boolean;
  placeholder?: string;
  autoFocus?: boolean;
  items: readonly Item[];
  itemKey: (item: Item) => string;
  /** What stands in the field after an item was chosen. */
  itemText: (item: Item) => string;
  /** How an item looks in the list, where its text is not enough. */
  show?: (item: Item) => ReactNode;
  onPick?: (item: Item) => void;
  /** Said below the field while there is nothing to choose from. */
  note?: string | undefined;
}

/** A text field that suggests known things while typing. Other text stays possible. */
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
  items,
  itemKey,
  itemText,
  show = itemText,
  onPick,
  note,
}: SuggestProps<Item>) {
  return (
    <FieldFrame label={label} hint={hint} optional={optional ?? false} error={error}>
      {(frame) => (
        <Autocomplete.Root
          items={items as Item[]}
          value={value}
          onValueChange={(text, details) => {
            // Escape closes the list or the window around it, but keeps what was typed.
            if (details.reason === "escape-key") details.allowPropagation();
            else onChange(text);
          }}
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
          />
          <Autocomplete.Portal hidden={items.length === 0 && !note}>
            <Autocomplete.Positioner className={styles.layer} sideOffset={4} align="start">
              <Autocomplete.Popup className={styles.popup}>
                <Autocomplete.Status className={styles.status}>
                  {items.length === 0 ? note : null}
                </Autocomplete.Status>
                <Autocomplete.List>
                  {(item: Item) => (
                    <Autocomplete.Item
                      key={itemKey(item)}
                      value={item}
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
