import { Check, Copy } from "lucide-react";
import { useEffect, useState } from "react";
import { IconButton } from "./Button";
import styles from "./CopyText.module.css";

/** Text for another program, with a button that copies it. */
export function CopyText({ text, label }: { text: string; label: string }) {
  const [said, setSaid] = useState("");

  useEffect(() => {
    if (!said) return;
    const timer = setTimeout(() => setSaid(""), 2000);
    return () => clearTimeout(timer);
  }, [said]);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setSaid("Copied");
    } catch {
      setSaid("Copying is not allowed here. Select the text instead.");
    }
  };

  return (
    <p className={styles.copy}>
      <code>{text}</code>
      <IconButton icon={said === "Copied" ? Check : Copy} label={label} onClick={copy} />
      {/* Seen and heard: the same words tell everybody whether it worked. */}
      <span role="status">{said}</span>
    </p>
  );
}
