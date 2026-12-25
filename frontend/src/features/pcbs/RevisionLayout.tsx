import { useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link, Outlet, useLocation } from "@tanstack/react-router";
import { FolderGit2, Pencil } from "lucide-react";
import { api, type PcbRevisionDetail, read } from "@/api";
import { useMay } from "@/app/session";
import { MoveText, WaitsFor } from "@/features/reviews/Move";
import { ReleaseStatus } from "@/features/shared/States";
import { ButtonLink, ExternalIcon, IconButton } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { Muted } from "@/ui/Feedback";
import { Banner, Page } from "@/ui/Page";
import { Day } from "@/ui/Time";
import { revisionQueries } from "./queries";
import { RevisionForm } from "./RevisionForm";

const route = getRouteApi("/pcb-revisions/$id");

const tabNames: Record<string, string> = {
  health: "Health",
  cost: "Cost",
  files: "Files",
  changes: "Changes",
  downloads: "Downloads",
};

/** What all tabs of a revision have in common. It stays while people change between them. */
export function RevisionLayout() {
  const { id } = route.useParams();
  const { data: revision } = useSuspenseQuery(revisionQueries.one(id));
  const may = useMay();
  const tab = useLocation({ select: ({ pathname }) => tabNames[pathname.split("/")[3] ?? ""] });
  const { pcb } = revision;
  const title = `${pcb.name} revision ${revision.name}`;
  return (
    <Page
      title={title}
      tab={tab ? `${tab} of ${title}` : title}
      lead={revision.pcb_description}
      trail={[
        <Link key="pcbs" to="/pcbs">
          PCBs
        </Link>,
        <Link key="pcb" to="/pcbs/$id" params={{ id: pcb.id }}>
          {pcb.name}
        </Link>,
      ]}
      meta={
        <>
          <ReleaseStatus state={revision.state} replaced={revision.replaced} />
          <Decision revision={revision} />
        </>
      }
      tools={
        <>
          {revision.repository_url && (
            <ExternalIcon
              icon={FolderGit2}
              href={revision.repository_url}
              target="_blank"
              rel="noreferrer"
              label="Repository"
            />
          )}
          {revision.can_edit && <EditRevision revision={revision} />}
        </>
      }
      tabs={
        <>
          <Link to="/pcb-revisions/$id" params={{ id }} activeOptions={{ exact: true }}>
            BOM
          </Link>
          {may("part.view") && (
            <Link to="/pcb-revisions/$id/health" params={{ id }}>
              Health
            </Link>
          )}
          {may("cost.view") && (
            <Link to="/pcb-revisions/$id/cost" params={{ id }}>
              Cost
            </Link>
          )}
          <Link to="/pcb-revisions/$id/files" params={{ id }}>
            Files
          </Link>
          <Link to="/pcb-revisions/$id/changes" params={{ id }}>
            Changes
          </Link>
          <Link to="/pcb-revisions/$id/downloads" params={{ id }}>
            Downloads
          </Link>
        </>
      }
    >
      <OpenRevision revision={revision} />
      <Outlet />
    </Page>
  );
}

function Decision({ revision }: { revision: PcbRevisionDetail }) {
  const { state, decided_at, decided_by, id } = revision;
  if (state !== "approved" || !decided_at || !decided_by) return null;
  return (
    <Muted>
      Released on <Day at={decided_at} /> by {decided_by.name}.{" "}
      <Link to="/reviews/$kind/$id" params={{ kind: "pcb_revision", id }}>
        Open review
      </Link>
    </Muted>
  );
}

function EditRevision({ revision }: { revision: PcbRevisionDetail }) {
  const { id, name, notes, repository_ref, version } = revision;
  return (
    <Dialog
      trigger={<IconButton icon={Pencil} label="Edit" />}
      title={`Edit ${revision.pcb.name} revision ${name}`}
    >
      {(close) => (
        <RevisionForm
          initial={{ name, notes, repository_ref }}
          button="Save"
          send={(body) =>
            read(
              api.PUT("/api/v1/pcb-revisions/{revision_id}", {
                params: { path: { revision_id: id } },
                body: { ...body, version },
              }),
            )
          }
          done={close}
        />
      )}
    </Dialog>
  );
}

/** What is still missing before it can be built. */
function OpenRevision({ revision }: { revision: PcbRevisionDetail }) {
  const { state, id, bom_name, pending, move } = revision;
  if (state === "approved") return null;
  if (state === "discarded" || state === "rejected") {
    return (
      <Banner
        tools={
          <ButtonLink to="/reviews/$kind/$id" params={{ kind: "pcb_revision", id }}>
            Open review
          </ButtonLink>
        }
      >
        This revision was {state}.
      </Banner>
    );
  }
  const waiting = state === "in_review";
  return (
    <Banner
      tools={
        (waiting || bom_name) && (
          <ButtonLink to="/reviews/$kind/$id" params={{ kind: "pcb_revision", id }}>
            {waiting ? "Open review" : "Review and send"}
          </ButtonLink>
        )
      }
    >
      <p>
        {waiting
          ? "This revision is in review."
          : bom_name
            ? "This revision is a draft."
            : "This revision is a draft. Upload its BOM first."}
      </p>
      <Muted>{waiting ? <WaitsFor people={pending} /> : move && <MoveText move={move} />}</Muted>
    </Banner>
  );
}
