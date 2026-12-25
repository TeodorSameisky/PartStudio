import { Toast } from "@base-ui/react/toast";
import { X } from "lucide-react";
import { IconButton } from "./Button";
import styles from "./Notices.module.css";

const manager = Toast.createToastManager();

/**
 * Says that something worked when the page itself does not show it. Never the only place for
 * something important, because it disappears after a few seconds.
 */
export function notify(text: string): void {
  manager.add({ description: text });
}

export function Notices() {
  return (
    <Toast.Provider toastManager={manager}>
      <Toast.Portal>
        <Toast.Viewport className={styles.viewport}>
          <List />
        </Toast.Viewport>
      </Toast.Portal>
    </Toast.Provider>
  );
}

function List() {
  const { toasts, close } = Toast.useToastManager();
  return toasts.map((toast) => (
    <Toast.Root key={toast.id} toast={toast} className={styles.notice}>
      <Toast.Content className={styles.content}>
        <Toast.Description className={styles.text} />
        <IconButton icon={X} label="Close" onClick={() => close(toast.id)} />
      </Toast.Content>
    </Toast.Root>
  ));
}
