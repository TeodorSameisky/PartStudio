import { Tooltip } from "@base-ui/react/tooltip";
import { createLink } from "@tanstack/react-router";
import type { LucideIcon } from "lucide-react";
import type { ComponentProps, ReactElement, ReactNode } from "react";
import styles from "./Button.module.css";
import { classes } from "./classes";

/** "main" is the one action a page is about, "bad" cannot easily be undone. */
export type Look = "main" | "plain" | "quiet" | "bad" | "text";

interface ButtonProps extends ComponentProps<"button"> {
  look?: Look;
  /** Its action is running. A second click must not start it again. */
  busy?: boolean;
}

export function Button({ look = "plain", busy = false, className, onClick, ...rest }: ButtonProps) {
  return (
    <button
      type="button"
      {...rest}
      className={classes(styles.button, look !== "plain" && styles[look], className)}
      aria-disabled={busy || undefined}
      onClick={(event) => {
        // Not "disabled", because that would take the focus away while the action runs.
        if (busy) event.preventDefault();
        else onClick?.(event);
      }}
    />
  );
}

function ButtonAnchor({
  look = "plain",
  className,
  ...rest
}: ComponentProps<"a"> & { look?: Look }) {
  return (
    <a {...rest} className={classes(styles.button, look !== "plain" && styles[look], className)} />
  );
}

/** A link to a page of the app that looks like a button. */
export const ButtonLink = createLink(ButtonAnchor);

/** The same for a file or another website. */
export const ExternalButton = ButtonAnchor;

/** The buttons at the end of a form or a dialog. */
export function Actions({ children }: { children: ReactNode }) {
  return <div className={styles.actions}>{children}</div>;
}

/** The words for an icon, shown beside it on hover and focus. */
export function Hint({
  text,
  follow = false,
  children,
}: {
  text: string;
  /** Stays at the pointer, for something that has more than one place to point at. */
  follow?: boolean;
  children: ReactElement;
}) {
  return (
    <Tooltip.Root trackCursorAxis={follow ? "x" : "none"}>
      <Tooltip.Trigger render={children} />
      <Tooltip.Portal>
        <Tooltip.Positioner sideOffset={6} className={styles.layer}>
          <Tooltip.Popup className={styles.tooltip}>{text}</Tooltip.Popup>
        </Tooltip.Positioner>
      </Tooltip.Portal>
    </Tooltip.Root>
  );
}

interface IconProps {
  icon: LucideIcon;
  /** What it does, for the tooltip and for screen readers. */
  label: string;
  /** The words of the tooltip, where the label says more than a sighted person needs. */
  hint?: string;
}

export function IconButton({
  icon: Icon,
  label,
  hint,
  className,
  ...rest
}: IconProps & Omit<ComponentProps<"button">, "children">) {
  return (
    <Hint text={hint ?? label}>
      <button
        type="button"
        {...rest}
        className={classes(styles.icon, className)}
        aria-label={label}
      >
        <Icon size={16} aria-hidden />
      </button>
    </Hint>
  );
}

function IconAnchor({
  icon: Icon,
  label,
  hint,
  className,
  ...rest
}: IconProps & Omit<ComponentProps<"a">, "children">) {
  return (
    <Hint text={hint ?? label}>
      <a {...rest} className={classes(styles.icon, className)}>
        <Icon size={16} aria-hidden />
        <span className="visually-hidden">{label}</span>
      </a>
    </Hint>
  );
}

/** An icon that leads to a page of the app. */
export const IconLink = createLink(IconAnchor);

/** An icon that leads to a file or to another website. */
export const ExternalIcon = IconAnchor;
