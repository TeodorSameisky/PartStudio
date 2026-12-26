import { Dialog as Base } from "@base-ui/react/dialog";
import { X } from "lucide-react";
import { type ReactElement, type ReactNode, type RefObject, useRef, useState } from "react";
import { Actions, Button, IconButton } from "./Button";
import { classes } from "./classes";
import styles from "./Dialog.module.css";

interface DialogProps {
  title: string;
  /** Opens it. Without one, "open" and "onClose" decide. */
  trigger?: ReactElement;
  open?: boolean;
  onClose?: () => void;
  text?: ReactNode;
  /** "large" for something to look at. */
  size?: "large";
  /** What gets the focus first. Otherwise it is the first thing that can have it. */
  focus?: RefObject<HTMLElement | null>;
  children: ReactNode | ((close: () => void) => ReactNode);
}

/** A window above the page for one short task. The focus stays inside and returns afterwards. */
export function Dialog({
  title,
  trigger,
  open,
  onClose,
  text,
  size,
  focus,
  children,
}: DialogProps) {
  const [opened, setOpened] = useState(false);
  const shown = open ?? opened;
  const close = () => {
    setOpened(false);
    onClose?.();
  };
  return (
    <Base.Root
      open={shown}
      // A click beside it must not throw away what somebody typed.
      disablePointerDismissal
      onOpenChange={(next) => (next ? setOpened(true) : close())}
    >
      {trigger && <Base.Trigger render={trigger} />}
      <Base.Portal>
        <Base.Backdrop className={styles.backdrop} />
        <Base.Viewport className={styles.viewport}>
          <Base.Popup className={classes(styles.popup, size && styles[size])} initialFocus={focus}>
            <div className={styles.head}>
              <Base.Title className={styles.title}>{title}</Base.Title>
              <IconButton icon={X} label="Close" onClick={close} />
            </div>
            {text && (
              <Base.Description render={<div />} className={styles.text}>
                {text}
              </Base.Description>
            )}
            {typeof children === "function" ? children(close) : children}
          </Base.Popup>
        </Base.Viewport>
      </Base.Portal>
    </Base.Root>
  );
}

/** A yes or no question. The safe answer has the focus. */
export function ConfirmDialog({
  open,
  title,
  text,
  button,
  cancel = "Cancel",
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  text: ReactNode;
  button: string;
  cancel?: string;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const safe = useRef<HTMLButtonElement>(null);
  return (
    <Base.Root open={open} onOpenChange={(next) => !next && onCancel()}>
      <Base.Portal>
        <Base.Backdrop className={styles.backdrop} />
        <Base.Viewport className={styles.viewport}>
          <Base.Popup className={styles.popup} initialFocus={safe}>
            <div className={styles.head}>
              <Base.Title className={styles.title}>{title}</Base.Title>
            </div>
            <Base.Description render={<div />} className={styles.text}>
              {text}
            </Base.Description>
            <Actions>
              <Button look="bad" onClick={onConfirm}>
                {button}
              </Button>
              <Button ref={safe} onClick={onCancel}>
                {cancel}
              </Button>
            </Actions>
          </Base.Popup>
        </Base.Viewport>
      </Base.Portal>
    </Base.Root>
  );
}
