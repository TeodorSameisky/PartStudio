import { useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi, Link } from "@tanstack/react-router";
import { Ban, History, Link2, Pencil } from "lucide-react";
import { inAddress, type OpenRevision, type PartDetail } from "@/api";
import { useMay } from "@/app/session";
import { Offers } from "@/features/pricing/Offers";
import { MoveText, WaitsFor } from "@/features/reviews/Move";
import { PartLink, Several } from "@/features/shared/Names";
import { StateStatus } from "@/features/shared/States";
import { ButtonLink, IconButton, IconLink } from "@/ui/Button";
import { Muted } from "@/ui/Feedback";
import { notify } from "@/ui/Notices";
import { Banner, Columns, Fact, Facts, Page, Section } from "@/ui/Page";
import { Status } from "@/ui/Status";
import { Day } from "@/ui/Time";
import { DoNotUse, UseAgain } from "./DoNotUse";
import { PartMpns } from "./PartMpns";
import { organisationQueries, partQueries } from "./queries";
import { Usage } from "./Usage";

const route = getRouteApi("/parts/$kpn");

export function PartPage() {
  const { kpn } = route.useParams();
  const { data: part } = useSuspenseQuery(partQueries.one(kpn));
  const may = useMay();

  return (
    <Page
      title={part.kpn}
      lead={part.description}
      trail={[
        <Link key="parts" to="/parts">
          Parts
        </Link>,
        <Link key="category" to="/parts" search={{ category: part.category }}>
          {part.category_name}
        </Link>,
      ]}
      meta={<PartState part={part} />}
      tools={
        <>
          {part.can_edit && (
            <IconLink to="/parts/$kpn/edit" params={{ kpn }} icon={Pencil} label="Edit" />
          )}
          {may("part.draft") && !part.do_not_use && (
            <DoNotUse kpn={kpn} trigger={<IconButton icon={Ban} label="Do not use any more" />} />
          )}
          {part.number_is_final && <CopyLink kpn={part.kpn} />}
          <IconLink to="/parts/$kpn/history" params={{ kpn }} icon={History} label="History" />
        </>
      }
    >
      {part.do_not_use && (
        <Banner tools={may("part.draft") && <UseAgain kpn={kpn} />}>
          <Status tone="bad">
            Do not use
            {part.replaced_by && (
              <>
                , replaced by <PartLink kpn={part.replaced_by} />
              </>
            )}
          </Status>
          {part.do_not_use_reason && <p>{part.do_not_use_reason}</p>}
        </Banner>
      )}
      {part.open_revision && (
        <OpenRevisionBanner revision={part.open_revision} first={!part.approved} />
      )}
      <Columns facts={<PartFacts part={part} />}>
        <PartMpns part={part} />
        {may("cost.view") && <Offers of="part" id={kpn} name={kpn} />}
        {may("product.view") && <Usage kpn={kpn} />}
      </Columns>
    </Page>
  );
}

/** For the drawing, the ERP system or the symbol of the part in an EDA tool. */
function CopyLink({ kpn }: { kpn: string }) {
  const address = `${window.location.origin}/parts/${inAddress(kpn)}`;
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(address);
      notify("The link was copied. It never changes.");
    } catch {
      notify(`The browser does not allow copying. The link is ${address}`);
    }
  };
  return <IconButton icon={Link2} label="Copy link" onClick={copy} />;
}

function PartState({ part }: { part: PartDetail }) {
  if (part.approved) return <StateStatus state="approved" />;
  return <Status tone="none">Not approved</Status>;
}

/** What waits for an approval, and the way there. */
function OpenRevisionBanner({ revision, first }: { revision: OpenRevision; first: boolean }) {
  const { state, move } = revision;
  const name = first ? "This part" : `Revision ${revision.number}`;
  const waiting = state === "in_review";
  return (
    <Banner
      tools={
        <ButtonLink to="/reviews/$kind/$id" params={{ kind: "part_revision", id: revision.id }}>
          {waiting ? "Open review" : "Review and send"}
        </ButtonLink>
      }
    >
      <p>
        {name} is {waiting ? "in review" : "a draft"}
        {revision.change_reason ? `: ${revision.change_reason}` : "."}
      </p>
      {waiting ? (
        <Muted>
          <WaitsFor people={revision.pending} />
        </Muted>
      ) : (
        move && (
          <Muted>
            <MoveText move={move} />
          </Muted>
        )
      )}
    </Banner>
  );
}

function PartFacts({ part }: { part: PartDetail }) {
  const { data: organisations } = useSuspenseQuery(organisationQueries.all());
  return (
    <>
      <Section title="Values">
        <Facts>
          {part.values.map((one) => (
            <Fact key={one.parameter} name={one.name}>
              {one.value || <Muted>Not set</Muted>}
            </Fact>
          ))}
          <Fact name="Category">
            <Link to="/parts" search={{ category: part.category }}>
              {part.category_name}
            </Link>
          </Fact>
          {organisations.length > 1 && (
            <Fact name="Organisation">
              <Link to="/parts" search={{ organisation: part.organisation.id }}>
                {part.organisation.name}
              </Link>
            </Fact>
          )}
          {part.replaces.length > 0 && (
            <Fact name="Replaces">
              <Several items={part.replaces} itemKey={(kpn) => kpn}>
                {(kpn) => <PartLink kpn={kpn} />}
              </Several>
            </Fact>
          )}
        </Facts>
      </Section>
      {part.notes && (
        <Section title="Notes">
          <p style={{ whiteSpace: "pre-line" }}>{part.notes}</p>
        </Section>
      )}
      {part.approved && part.approved_at && (
        <Section title="Approval">
          <p>
            <Link to="/reviews/$kind/$id" params={{ kind: "part_revision", id: part.revision_id }}>
              Revision {part.revision}
            </Link>
            , approved on <Day at={part.approved_at} />
            {part.approved_by && ` by ${part.approved_by.name}`}
          </p>
        </Section>
      )}
    </>
  );
}
