import { useSuspenseQuery } from "@tanstack/react-query";
import type { ReviewPanel } from "@/api";
import { Change } from "@/features/cad/Change";
import { cadQueries } from "@/features/cad/queries";

/** Symbols, footprints and 3D models, for a part or only for the library. */
export function CadReview({ panel }: { panel: Pick<ReviewPanel, "id"> }) {
  const { data: change } = useSuspenseQuery(cadQueries.change(panel.id));
  return <Change change={change} />;
}
