import type { ConversationEntry, ConversationImage, ReviewPanel } from "@/api";
import { steps } from "@/labels";
import { Muted } from "@/ui/Feedback";
import { Section } from "@/ui/Page";
import { Avatar } from "@/ui/People";
import { Moment } from "@/ui/Time";
import styles from "./Review.module.css";

/** Steps and comments in the order in which they happened. */
export function Conversation({ panel }: { panel: ReviewPanel }) {
  return (
    <Section title="Conversation">
      {panel.conversation.length === 0 ? (
        <Muted>Nobody has written anything yet.</Muted>
      ) : (
        <ol className={styles.entries}>
          {panel.conversation.map((entry) => (
            <li key={entry.id} className={styles.entry}>
              <Avatar person={entry.author} />
              <div>
                <header>
                  <strong>{entry.author.name}</strong>
                  {entry.via && ` via ${entry.via}`}, <Moment at={entry.at} />
                </header>
                <Muted>
                  {steps[entry.step]}
                  {entry.person && `: ${entry.person.name}`}
                </Muted>
                {entry.text && <p>{entry.text}</p>}
                {entry.images.length > 0 && <Images panel={panel} entry={entry} />}
              </div>
            </li>
          ))}
        </ol>
      )}
    </Section>
  );
}

/** Small ones, each of which opens the whole image in a new tab. */
function Images({ panel, entry }: { panel: ReviewPanel; entry: ConversationEntry }) {
  return (
    <ul className={styles.images}>
      {entry.images.map((image, index) => {
        const address = `/api/v1/reviews/${panel.kind}/${panel.id}/images/${image.id}`;
        return (
          <li key={image.id}>
            <a href={address} target="_blank" rel="noreferrer">
              <img
                src={`${address}?small=true`}
                {...sizeOf(image)}
                alt={`${index + 1} of ${entry.images.length}, open in full size`}
                loading="lazy"
              />
            </a>
          </li>
        );
      })}
    </ul>
  );
}

/** At most 320 by 240 pixels. Known before the image is loaded, so nothing on the page moves. */
function sizeOf({ width, height }: ConversationImage): { width: number; height: number } {
  const share = Math.min(1, 320 / width, 240 / height);
  const shown = (side: number) => Math.max(1, Math.round(side * share));
  return { width: shown(width), height: shown(height) };
}
