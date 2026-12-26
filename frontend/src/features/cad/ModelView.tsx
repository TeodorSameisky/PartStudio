import { useEffect, useRef, useState } from "react";
import { ErrorText, Muted } from "@/ui/Feedback";
import styles from "./Cad.module.css";

/**
 * A 3D view that people can turn. It is loaded when it comes into sight, and given up when it
 * leaves, because browsers show only a few of them at a time.
 */
export function ModelView({
  source,
  name,
  zoom = false,
}: {
  source: string;
  name: string;
  /** For a view of its own window: with the mouse wheel and the keyboard. */
  zoom?: boolean;
}) {
  const frame = useRef<HTMLDivElement>(null);
  const [shown, setShown] = useState(false);
  const [error, setError] = useState<unknown>();

  useEffect(() => {
    const element = frame.current;
    if (!element) return;
    let view: AbortController | undefined;
    const seen = new IntersectionObserver(
      ([entry]) => {
        view?.abort();
        view = undefined;
        setShown(false);
        if (!entry?.isIntersecting) return;
        view = new AbortController();
        start(element, source, zoom, view.signal).then(setShown, setError);
      },
      { rootMargin: "200px" },
    );
    seen.observe(element);
    return () => {
      seen.disconnect();
      view?.abort();
    };
  }, [source, zoom]);

  if (error) {
    const old = "This browser cannot show 3D views.";
    return <ErrorText error={error} message={error instanceof ViewError ? error.message : old} />;
  }
  const label = `3D view of ${name}`;
  const keys = "Arrow keys turn it, plus and minus change its size.";
  return (
    <div
      ref={frame}
      className={styles.model}
      {...(zoom
        ? { role: "application", tabIndex: 0, "aria-label": `${label}. ${keys}` }
        : { role: "img", "aria-label": label })}
    >
      {!shown && <Muted>Loading the 3D view…</Muted>}
    </div>
  );
}

class ViewError extends Error {}

/** Shows the view until the signal ends it. The answer is whether there is something to see. */
async function start(
  frame: HTMLElement,
  source: string,
  zoom: boolean,
  signal: AbortSignal,
): Promise<boolean> {
  try {
    const [{ showModel }, answer] = await Promise.all([
      import("./model-view"),
      fetch(source, { signal }),
    ]);
    if (!answer.ok) throw new ViewError("The 3D view could not be loaded.");
    const end = await showModel(frame, await answer.arrayBuffer(), zoom);
    if (signal.aborted) end();
    else signal.addEventListener("abort", end);
    return !signal.aborted;
  } catch (error) {
    if (signal.aborted) return false;
    throw error;
  }
}
