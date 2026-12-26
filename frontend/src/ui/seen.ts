import { useEffect, useRef, useState } from "react";

/** Whether an element has come close to what people see. Before that, it need not load anything. */
export function useSeen<Place extends Element>(wait: boolean) {
  const place = useRef<Place>(null);
  const [seen, setSeen] = useState(!wait);
  useEffect(() => {
    if (seen || !place.current) return;
    const watch = new IntersectionObserver(
      ([entry]) => {
        if (entry?.isIntersecting) setSeen(true);
      },
      { rootMargin: "400px" },
    );
    watch.observe(place.current);
    return () => watch.disconnect();
  }, [seen]);
  return [place, seen] as const;
}
