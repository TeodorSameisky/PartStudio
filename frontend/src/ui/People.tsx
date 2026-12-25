import type { PersonRef } from "@/api";
import { classes } from "./classes";
import styles from "./People.module.css";

function initials(name: string): string {
  const words = name.split(/\s+/).filter(Boolean);
  const first = words[0]?.[0] ?? "?";
  const last = words.length > 1 ? (words.at(-1)?.[0] ?? "") : "";
  return (first + last).toUpperCase();
}

/** The picture of a person, or the initials on a colour that stays the same. */
export function Avatar({ person, large = false }: { person: PersonRef; large?: boolean }) {
  const size = large && styles.large;
  if (person.picture) {
    // The address contains the picture, so browsers can keep it for as long as they like.
    const source = `/api/v1/people/${person.id}/picture?small=${!large}&v=${person.picture}`;
    return <img className={classes(styles.avatar, size)} src={source} alt="" loading="lazy" />;
  }
  const tone = Number.parseInt(person.id.slice(-1), 16) % 8;
  return (
    <span className={classes(styles.avatar, styles[`tone${tone}`], size)} aria-hidden>
      {initials(person.name)}
    </span>
  );
}

export function Person({ person }: { person: PersonRef }) {
  return (
    <span className={styles.person}>
      <Avatar person={person} />
      {person.name}
    </span>
  );
}

export function People({ people }: { people: readonly PersonRef[] }) {
  return (
    <span className={styles.people}>
      {people.map((person) => (
        <Person key={person.id} person={person} />
      ))}
    </span>
  );
}
