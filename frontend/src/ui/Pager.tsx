import { ChevronLeft, ChevronRight } from "lucide-react";
import { count } from "@/format";
import { IconButton } from "./Button";
import styles from "./Pager.module.css";

/** "101 to 200 of 5,213 parts", with a way to the next ones. */
export function Pager({
  page,
  pageSize,
  total,
  one,
  many,
  onPage,
}: {
  page: number;
  pageSize: number;
  total: number;
  one: string;
  many?: string;
  onPage: (page: number) => void;
}) {
  const last = Math.max(1, Math.ceil(total / pageSize));
  const all = count(total, one, many);
  if (last === 1) return <p className={styles.pager}>{all}</p>;
  const first = (page - 1) * pageSize + 1;
  return (
    <nav aria-label="Pages" className={styles.pager}>
      <span aria-live="polite">
        {first.toLocaleString("en-GB")} to{" "}
        {Math.min(page * pageSize, total).toLocaleString("en-GB")} of {all}
      </span>
      <IconButton
        icon={ChevronLeft}
        label="Previous page"
        disabled={page <= 1}
        onClick={() => onPage(page - 1)}
      />
      <IconButton
        icon={ChevronRight}
        label="Next page"
        disabled={page >= last}
        onClick={() => onPage(page + 1)}
      />
    </nav>
  );
}
