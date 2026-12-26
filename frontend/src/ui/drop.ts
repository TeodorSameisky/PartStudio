/** Files that somebody drops on a part of the page. */
import { type DragEvent, useState } from "react";

interface Drop {
  /** Somebody holds a file above it. */
  above: boolean;
  /** For the element that takes the files. A button has to do the same without a mouse. */
  target: {
    onDragOver: (event: DragEvent) => void;
    onDrop: (event: DragEvent) => void;
    onDragLeave: (event: DragEvent) => void;
  };
}

export function useDrop(take: (files: File[]) => void): Drop {
  const [above, setAbove] = useState(false);
  const drag = (event: DragEvent) => {
    if (!event.dataTransfer.types.includes("Files")) return;
    event.preventDefault(); // or the browser would open the file instead of this page
    setAbove(event.type === "dragover");
    if (event.type === "drop") take([...event.dataTransfer.files]);
  };
  const leave = (event: DragEvent) => {
    const inside = event.currentTarget.contains(event.relatedTarget as Node | null);
    if (!inside) drag(event);
  };
  return { above, target: { onDragOver: drag, onDrop: drag, onDragLeave: leave } };
}
