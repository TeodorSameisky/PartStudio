import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { UserPlus, X } from "lucide-react";
import { api, type PersonRef, type ReviewAction, type ReviewPanel, read } from "@/api";
import { ActionDialog } from "@/ui/ActionDialog";
import { Actions, Button, IconButton } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { Muted } from "@/ui/Feedback";
import { SelectField } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";
import { ImageText } from "@/ui/ImageText";
import { notify } from "@/ui/Notices";
import { Section } from "@/ui/Page";
import { Person } from "@/ui/People";
import { MoveText } from "./Move";
import { reviewQueries } from "./queries";
import styles from "./Review.module.css";
import { sendComment, sendStep } from "./steps";

/** Buttons send this instead of the name of a step when somebody only writes something. */
const COMMENT = "comment";

/** What this person can do now. The server decides what that is. */
export function Decision({ panel }: { panel: ReviewPanel }) {
  const { options, state } = panel;
  return (
    <section className={styles.decision} aria-label="Decision">
      {state === "in_review" ? <Reviewers panel={panel} /> : <Outcome panel={panel} />}
      {options.send && <SendForm panel={panel} />}
      {!options.send && (options.approve || options.send_back || options.comment) && (
        <DecisionForm panel={panel} />
      )}
      {(options.take_back || options.discard) && (
        <div className={styles.more}>
          {options.take_back && <Step panel={panel} action="take_back" button="Take back" />}
          {options.discard && (
            <Step
              panel={panel}
              action="discard"
              button="Discard"
              title={`Discard ${panel.name}?`}
              reason="Why is it no longer needed?"
            />
          )}
        </div>
      )}
    </section>
  );
}

/** How it ended, or why it came back. */
function Outcome({ panel }: { panel: ReviewPanel }) {
  if (!panel.move || panel.move.step === "comment") return null;
  return (
    <p>
      <MoveText move={panel.move} />
    </p>
  );
}

// --- Who should look at it ---------------------------------------------------

function Reviewers({ panel }: { panel: ReviewPanel }) {
  const { reviewers, options } = panel;
  const waiting = reviewers.filter((one) => one.pending);
  const answered = reviewers.filter((one) => !one.pending);
  return (
    <Section
      title="Waits for"
      tools={
        options.ask && (
          <Dialog
            trigger={<IconButton icon={UserPlus} label="Ask someone to look at this" />}
            title="Ask someone to look at this"
          >
            {(close) => <AskForm panel={panel} close={close} />}
          </Dialog>
        )
      }
    >
      {waiting.length === 0 && <p>Everyone who can approve</p>}
      <ul className={styles.reviewers}>
        {waiting.map(({ person }) => (
          <li key={person.id}>
            <Person person={person} />
            {options.ask && <Unask panel={panel} person={person} />}
          </li>
        ))}
        {answered.map(({ person }) => (
          <li key={person.id}>
            <span>
              <Person person={person} /> <Muted>has answered</Muted>
            </span>
          </li>
        ))}
      </ul>
    </Section>
  );
}

function Unask({ panel, person }: { panel: ReviewPanel; person: PersonRef }) {
  return (
    <ActionDialog
      trigger={<IconButton icon={X} label={`Do not ask ${person.name}`} hint="Remove" />}
      title={`Do not ask ${person.name}?`}
      button="Remove"
      reason={false}
      send={() =>
        read(
          api.DELETE("/api/v1/reviews/{kind}/{subject_id}/reviewers/{person_id}", {
            params: { path: { kind: panel.kind, subject_id: panel.id, person_id: person.id } },
          }),
        )
      }
    />
  );
}

function AskForm({ panel, close }: { panel: ReviewPanel; close: () => void }) {
  const { data } = useQuery(reviewQueries.candidates(panel.kind, panel.id));
  const form = useForm({
    initial: { person: "" },
    send: (body) =>
      read(
        api.POST("/api/v1/reviews/{kind}/{subject_id}/reviewers", {
          params: { path: { kind: panel.kind, subject_id: panel.id } },
          body,
        }),
      ),
    done: close,
  });
  const names = (people: PersonRef[] | undefined, note: string) =>
    (people ?? []).map((one) => [one.id, `${one.name} (${note})`] as const);
  return (
    <Form form={form} guard={false}>
      <SelectField
        {...form.field("person")}
        label="Person"
        prompt="Choose a person"
        options={[...names(data?.approvers, "can approve"), ...names(data?.others, "can comment")]}
      />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          Ask
        </Button>
        <Button onClick={close}>Cancel</Button>
      </Actions>
    </Form>
  );
}

// --- Forms -------------------------------------------------------------------

/** For authors: send the draft, to one person or to everyone who can approve. */
function SendForm({ panel }: { panel: ReviewPanel }) {
  const { data } = useQuery(reviewQueries.candidates(panel.kind, panel.id));
  const form = useForm({
    initial: { to: "", text: "", images: [] as File[] },
    send: (values) => sendStep(panel, "submit", values),
    done: () => notify(`${panel.name} was sent for approval.`),
  });
  const people = (data?.approvers ?? []).map((one) => [one.id, one.name] as const);
  return (
    <Form form={form}>
      <SelectField
        {...form.field("to")}
        label="Send to"
        options={[["", "Everyone who can approve"], ...people]}
      />
      <ImageText
        {...form.field("text")}
        images={form.field("images")}
        label="Message"
        optional
        rows={2}
      />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          Send for approval
        </Button>
      </Actions>
    </Form>
  );
}

/** For everybody else: decide, or only say something. The text belongs to whatever is pressed. */
function DecisionForm({ panel }: { panel: ReviewPanel }) {
  const { options } = panel;
  const navigate = useNavigate();
  const release = panel.kind === "pcb_revision";
  const decides = options.approve || options.send_back;
  const form = useForm({
    initial: { text: "", images: [] as File[] },
    send: (values, button) =>
      button === COMMENT
        ? sendComment(panel, values)
        : sendStep(panel, button as ReviewAction, values),
    done: (_, button) => {
      if (button === COMMENT) {
        form.set({ text: "", images: [] });
        return;
      }
      const done = button === "approve" ? (release ? "released" : "approved") : "returned";
      notify(`${panel.name} was ${done}.`);
      navigate({ to: "/reviews" });
    },
  });
  const hint = options.approve && options.send_back ? "Only needed to return it." : undefined;
  return (
    <Form form={form}>
      {options.obstacle && <p>{options.obstacle}</p>}
      <ImageText
        {...form.field("text")}
        images={form.field("images")}
        label="Comment"
        hint={hint}
        optional
      />
      <FormError form={form} />
      <Actions>
        {options.approve && (
          <Button type="submit" value="approve" look="main" busy={form.busy}>
            {release ? "Release" : "Approve"}
          </Button>
        )}
        {options.send_back && (
          <Button type="submit" value="send_back" busy={form.busy}>
            Return
          </Button>
        )}
        {options.comment && (
          <Button type="submit" value={COMMENT} look={decides ? "quiet" : "plain"} busy={form.busy}>
            Comment
          </Button>
        )}
      </Actions>
    </Form>
  );
}

/** One step with a question before it. */
function Step({
  panel,
  action,
  button,
  title = `${button}?`,
  reason,
}: {
  panel: ReviewPanel;
  action: ReviewAction;
  button: string;
  title?: string;
  reason?: string;
}) {
  return (
    <ActionDialog
      trigger={<Button look="text">{button}</Button>}
      title={title}
      button={button}
      bad={action === "discard"}
      reason={reason ? { label: reason } : { label: "Message", optional: true }}
      send={(text) => sendStep(panel, action, { text })}
    />
  );
}
