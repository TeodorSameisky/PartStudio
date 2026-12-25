import { useSuspenseQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { Camera } from "lucide-react";
import type { Session } from "@/api";
import { useSession } from "@/app/session";
import { privilegesQuery } from "@/features/shared/queries";
import { IconButton } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { Muted } from "@/ui/Feedback";
import { Fact, Facts, Page, Section } from "@/ui/Page";
import { Avatar } from "@/ui/People";
import { PortraitForm } from "./PortraitForm";
import { SecurityKeys } from "./SecurityKeys";

export function AccountTabs() {
  return (
    <>
      <Link to="/account" activeOptions={{ exact: true }}>
        Profile
      </Link>
      <Link to="/account/ai-clients">AI clients</Link>
    </>
  );
}

function noteFor(session: Session, privileges: number): string {
  if (session.emergency) return "Everything, also when the sign-in provider does not work.";
  if (privileges === 0) return "Nothing yet. Ask an administrator to give you a role.";
  return "It comes from your roles. An administrator can change them.";
}

export function AccountPage() {
  const session = useSession();
  const { data: privileges } = useSuspenseQuery(privilegesQuery);
  const own = privileges.filter((one) => session.privileges.includes(one.code));
  const areas = Map.groupBy(own, (one) => one.area);
  return (
    <Page title="Account" tabs={session.ai_clients && <AccountTabs />}>
      <Section
        title="Profile"
        tools={
          <Dialog
            trigger={<IconButton icon={Camera} label="Change your picture" />}
            title="Your picture"
          >
            {(close) => <PortraitForm close={close} />}
          </Dialog>
        }
      >
        <Avatar person={session.person} large />
        <Facts>
          <Fact name="Name">{session.person.name}</Fact>
          <Fact name="Email">{session.email || <Muted>None</Muted>}</Fact>
          <Fact name={session.emergency || session.roles.length === 1 ? "Role" : "Roles"}>
            {session.emergency
              ? "Emergency administrator"
              : session.roles.join(", ") || <Muted>None yet</Muted>}
          </Fact>
        </Facts>
      </Section>
      {session.emergency && <SecurityKeys />}
      <Section title="What you may do" note={noteFor(session, own.length)}>
        <Facts>
          {[...areas].map(([area, list]) => (
            <Fact key={area} name={area}>
              <ul>
                {list.map((one) => (
                  <li key={one.code}>{one.label}</li>
                ))}
              </ul>
            </Fact>
          ))}
        </Facts>
      </Section>
    </Page>
  );
}
