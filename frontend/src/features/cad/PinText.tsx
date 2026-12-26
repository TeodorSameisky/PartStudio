import type { ReactNode } from "react";
import styles from "./Cad.module.css";

const MARKUP = /([~_^])\{([^{}]*)\}/g;
const LOOKS: Record<string, string | undefined> = {
  "~": styles.bar,
  _: styles.sub,
  "^": styles.sup,
};

/** Text as KiCad writes it beside a pin: `~{RESET}` has a line above it. */
export function PinText({
  children,
  as: Piece = "span",
}: {
  children: string;
  /** `tspan` in a drawing. */
  as?: "span" | "tspan";
}) {
  // Always three: the text before a mark, the mark, and what it stands for.
  const parts = children.split(MARKUP);
  const shown: ReactNode[] = [];
  for (let index = 0; index < parts.length; index += 3) {
    const mark = parts[index + 1];
    shown.push(parts[index]);
    if (mark) {
      shown.push(
        <Piece key={index} className={LOOKS[mark]}>
          {parts[index + 2]}
        </Piece>,
      );
    }
  }
  return shown;
}

/** The same where there is only text. */
export const plain = (text: string) => text.replaceAll(MARKUP, "$2");
