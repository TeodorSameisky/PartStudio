import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import type { PartCad } from "@/api";
import { OpenWork } from "@/features/reviews/OpenWork";
import { ErrorText, Loading, Muted } from "@/ui/Feedback";
import { Fact, Facts, Section } from "@/ui/Page";
import { Convention } from "./Convention";
import { EditCad } from "./EditCad";
import { Findings } from "./Findings";
import { cadQueries } from "./queries";
import { ContentTiles, DownloadIcon } from "./Tiles";

const TITLE = "CAD data";

/** The symbol, the footprint and the 3D model of a part. */
export function PartCadSection({ kpn }: { kpn: string }) {
  const { data, error } = useQuery(cadQueries.part(kpn));
  if (data) return <Content kpn={kpn} cad={data} />;
  return <Section title={TITLE}>{error ? <ErrorText error={error} /> : <Loading />}</Section>;
}

/**
 * The first CAD data of a part is prepared here. Later, what is approved stays here until a
 * change of it is approved too. Such a change is prepared on the page of its review.
 */
function Content({ kpn, cad }: { kpn: string; cad: PartCad }) {
  const navigate = useNavigate();
  const { approved, open } = cad;
  const shown = approved ?? open;
  const content = shown && (
    <>
      {open && !open.with_part && (
        <OpenWork kind="cad_revision" name={approved ? "A change" : "This"} work={open} />
      )}
      <ContentTiles
        content={shown}
        tools={cad.can_download ? (item) => <DownloadIcon item={item} /> : undefined}
        about={(item) => !item.approved && <Convention item={item} />}
      />
      {!approved && <Findings errors={shown.errors} notes={shown.notes} />}
      <Facts>
        <Fact name="Value">{shown.value || cad.automatic_value}</Fact>
      </Facts>
    </>
  );

  if (!cad.can_edit || (approved && open)) {
    return <Section title={TITLE}>{content ?? <Muted>None yet.</Muted>}</Section>;
  }
  return (
    <EditCad
      title={TITLE}
      note={open?.with_part && "This is sent and approved together with the part."}
      kpn={kpn}
      draft={{
        version: open?.version ?? null,
        content: shown,
        change_reason: approved ? "" : open?.needs_reason ? open.change_reason : null,
      }}
      automatic={cad.automatic_value}
      done={({ open: begun }) => {
        if (approved && begun) {
          navigate({ to: "/reviews/$kind/$id", params: { kind: "cad_revision", id: begun.id } });
        }
      }}
    >
      {content}
    </EditCad>
  );
}
