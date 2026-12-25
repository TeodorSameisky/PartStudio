import { Link } from "@tanstack/react-router";
import type { ProblemCount } from "@/api";
import { count } from "@/format";
import { lineProblems } from "@/labels";
import { Status } from "@/ui/Status";

/** What is wrong on a BOM, each with the way to its lines. */
export function Problems({ id, problems }: { id: string; problems: ProblemCount[] }) {
  return (
    <ul>
      {problems.map(({ problem, lines }) => (
        <li key={problem}>
          <Status tone="bad">
            {lineProblems[problem]}:{" "}
            <Link to="/pcb-revisions/$id" params={{ id }} search={{ problem }}>
              {count(lines, "BOM line")}
            </Link>
          </Status>
        </li>
      ))}
    </ul>
  );
}
