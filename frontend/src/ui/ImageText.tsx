import { ImagePlus, X } from "lucide-react";
import { type ComponentProps, type DragEvent, useRef, useState } from "react";
import { count } from "@/format";
import { IconButton } from "./Button";
import { classes } from "./classes";
import { type Bound, TextArea } from "./Field";
import styles from "./ImageText.module.css";
import { IMAGES, imageTypes, pastedFiles, useAddress } from "./images";
import { notify } from "./Notices";

type Props = Omit<ComponentProps<typeof TextArea>, "tools"> & { images: Bound<File[]> };

/** A text with images. They can be pasted, dropped or chosen, and are sent with the text. */
export function ImageText({ images, error, ...text }: Props) {
  const adder = useRef<HTMLButtonElement>(null);
  const chooser = useRef<HTMLInputElement>(null);
  const [above, setAbove] = useState(false);
  const chosen = images.value;

  const add = (files: readonly File[]) => {
    const suitable = files.filter((file) => imageTypes.includes(file.type));
    if (suitable.length < files.length) notify("Only JPEG, PNG and WebP images can be added.");
    const all = new Map([...chosen, ...suitable].map((file) => [keyOf(file), file]));
    if (all.size > chosen.length) images.onChange([...all.values()]);
  };
  const remove = (file: File) => {
    images.onChange(chosen.filter((one) => one !== file));
    adder.current?.focus(); // the button that had the focus is gone
  };
  const drag = (event: DragEvent) => {
    if (!event.dataTransfer.types.includes("Files")) return;
    event.preventDefault(); // or the browser would open the file instead of this page
    setAbove(event.type === "dragover");
    if (event.type === "drop") add([...event.dataTransfer.files]);
  };

  return (
    // biome-ignore lint/a11y/noStaticElementInteractions: the button does the same without a mouse
    <div
      className={classes(styles.frame, above && styles.above)}
      onPaste={(event) => {
        const files = pastedFiles(event.clipboardData);
        if (files.length === 0) return;
        event.preventDefault();
        add(files);
      }}
      onDragOver={drag}
      onDrop={drag}
      onDragLeave={(event) => {
        const inside = event.currentTarget.contains(event.relatedTarget as Node | null);
        if (!inside) drag(event);
      }}
    >
      <TextArea
        {...text}
        error={error ?? images.error}
        tools={
          <IconButton
            ref={adder}
            icon={ImagePlus}
            label="Add images"
            hint="Add images, or paste them into the text"
            onClick={() => chooser.current?.click()}
          />
        }
      />
      <input
        ref={chooser}
        type="file"
        hidden
        multiple
        accept={IMAGES}
        onChange={({ target }) => {
          add([...(target.files ?? [])]);
          target.value = ""; // so that the same file can be chosen again
        }}
      />
      {chosen.length > 0 && (
        <ul className={styles.images} aria-label="Images">
          {chosen.map((file, index) => (
            <Chosen key={keyOf(file)} file={file} number={index + 1} remove={() => remove(file)} />
          ))}
        </ul>
      )}
      <p role="status" className="visually-hidden">
        {chosen.length > 0 && count(chosen.length, "image")}
      </p>
    </div>
  );
}

function Chosen({ file, number, remove }: { file: File; number: number; remove: () => void }) {
  const address = useAddress(file);
  return (
    <li className={styles.image}>
      {address && <img src={address} alt={`${number}: ${file.name}`} />}
      <IconButton
        icon={X}
        label={`Remove image ${number}`}
        hint="Remove"
        className={styles.remove}
        onClick={remove}
      />
    </li>
  );
}

/** The same file twice helps nobody. */
function keyOf(file: File): string {
  return `${file.name} ${file.size} ${file.lastModified}`;
}
