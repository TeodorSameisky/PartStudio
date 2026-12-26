import { Status } from "@/ui/Status";
import styles from "./Cad.module.css";

/** What has to be corrected, and what whoever approves it should know. */
export function Findings({ errors, notes }: { errors: string[]; notes: string[] }) {
  if (errors.length + notes.length === 0) return null;
  return (
    <ul className={styles.findings}>
      {errors.map((text) => (
        <li key={text}>
          <Status tone="bad">{text}</Status>
        </li>
      ))}
      {notes.map((text) => (
        <li key={text}>
          <Status tone="wait">{text}</Status>
        </li>
      ))}
    </ul>
  );
}
