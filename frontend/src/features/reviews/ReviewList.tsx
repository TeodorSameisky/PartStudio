import { useSuspenseQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import type { ReviewItem } from "@/api";
import { Sub } from "@/features/shared/Names";
import { StateStatus } from "@/features/shared/States";
import { reviewKinds } from "@/labels";
import { Muted } from "@/ui/Feedback";
import { Page, Section } from "@/ui/Page";
import { Person } from "@/ui/People";
import { Status } from "@/ui/Status";
import { type Column, Table } from "@/ui/Table";
import { Day } from "@/ui/Time";
import { reviewQueries } from "./queries";

const what: Column<ReviewItem> = {
  key: "name",
  header: "What",
  main: true,
  cell: (item) => (
    <>
      <Link to={item.link}>{item.name}</Link>
      <Sub>{item.about}</Sub>
    </>
  ),
};

const kind: Column<ReviewItem> = {
  key: "kind",
  header: "Type",
  tight: true,
  cell: (item) => reviewKinds[item.kind] ?? item.kind,
};

const since: Column<ReviewItem> = {
  key: "since",
  header: "Since",
  tight: true,
  cell: (item) => <Day at={item.since} />,
};

const sentBy: Column<ReviewItem> = {
  key: "by",
  header: "Sent by",
  cell: (item) => item.move && <Person person={item.move.by} />,
};

const state: Column<ReviewItem> = {
  key: "state",
  header: "Status",
  cell: (item) =>
    item.move?.step === "returned" && item.state === "draft" ? (
      <Status tone="bad">Returned</Status>
    ) : (
      <StateStatus state={item.state} />
    ),
};

/** The start page: what waits for a decision, and how far the own work is. */
export function ReviewList() {
  const { data: inbox } = useSuspenseQuery(reviewQueries.inbox());
  const key = (item: ReviewItem) => `${item.kind} ${item.id}`;
  return (
    <Page title="Reviews">
      <Section title="Waiting for you">
        <Table
          label="Waiting for you"
          columns={[what, kind, sentBy, since]}
          rows={inbox.waiting}
          rowKey={key}
          empty="Nothing is waiting for you."
        />
      </Section>
      {inbox.others.length > 0 && (
        <Section title="Sent to someone else" note={<Muted>You could decide these too.</Muted>}>
          <Table
            label="Sent to someone else"
            columns={[what, kind, sentBy, since]}
            rows={inbox.others}
            rowKey={key}
          />
        </Section>
      )}
      <Section title="Your own work">
        <Table
          label="Your own work"
          columns={[what, kind, state, since]}
          rows={inbox.own}
          rowKey={key}
          empty="You have no drafts and nothing in review."
        />
      </Section>
    </Page>
  );
}
