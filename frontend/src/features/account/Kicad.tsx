import { useSuspenseQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, type Computer, type KicadAccess, type NewComputer, read } from "@/api";
import {
  DisconnectComputer,
  DisconnectPanel,
  PackageFacts,
  programColumn,
  usedColumn,
} from "@/features/shared/Computers";
import { kicadQuery } from "@/features/shared/queries";
import { count, formatNumber } from "@/format";
import { Actions, Button, ExternalButton, IconButton } from "@/ui/Button";
import { CopyText } from "@/ui/CopyText";
import { Dialog } from "@/ui/Dialog";
import { Muted } from "@/ui/Feedback";
import { TextField } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";
import { Fact, Facts, Page, Section } from "@/ui/Page";
import { type Column, Table } from "@/ui/Table";
import { Day } from "@/ui/Time";
import { useAccountTabs } from "./AccountPage";
import styles from "./Kicad.module.css";

/** The computers of this person on which KiCad uses the library, and what it gets. */
export function Kicad() {
  const { data: kicad } = useSuspenseQuery(kicadQuery);
  const columns: Column<Computer>[] = [
    { key: "name", header: "Computer", main: true, cell: (computer) => computer.name },
    {
      key: "created",
      header: "Connected",
      tight: true,
      cell: (computer) => <Day at={computer.created_at} />,
    },
    usedColumn,
    programColumn,
    {
      key: "actions",
      header: "Actions",
      actions: true,
      cell: (computer) => <DisconnectComputer computer={computer} />,
    },
  ];
  return (
    <Page title="Account" tab="KiCad" tabs={useAccountTabs()}>
      <Section
        title="Your computers"
        tools={<Connect version={kicad.version} />}
        note={`KiCad gets its parts, symbols and footprints from PartStudio. This pauses when you have not signed in to PartStudio for ${count(kicad.sign_in_days, "day")}, and continues after your next sign-in.`}
      >
        <Table
          label="Your computers"
          columns={columns}
          rows={kicad.computers}
          rowKey={(computer) => computer.id}
          empty="No computer is connected yet."
        />
      </Section>
      <PanelSection kicad={kicad} />
      <Section
        title="What KiCad gets"
        note="KiCad looks for changed parts every ten minutes. When a symbol or footprint is new, KiCad’s Plugin and Content Manager shows a red number at the next start. Click “Update” there, and then “Apply Pending Changes”."
      >
        <Facts>
          <Fact name="Parts">{formatNumber(kicad.parts)}</Fact>
          <PackageFacts made={kicad.package} />
        </Facts>
      </Section>
    </Page>
  );
}

/** Another way to the same parts: a page of PartStudio inside KiCad. */
function PanelSection({ kicad: { address, panel } }: { kicad: KicadAccess }) {
  return (
    <Section
      title="Remote Symbols panel"
      tools={
        <>
          {panel && <DisconnectPanel panel={panel} />}
          <SetUpPanel address={address} />
        </>
      }
      note="A panel beside the schematic. It shows the same parts with their drawings and places them with one click. Parts in review can be tried there before somebody decides. Footprints that your package does not have yet are copied into the project."
    >
      {panel ? (
        <Facts>
          <Fact name="Connected">
            <Day at={panel.created_at} />
          </Fact>
          <Fact name="Last used">
            {panel.last_used_at ? <Day at={panel.last_used_at} /> : "Never"}
          </Fact>
        </Facts>
      ) : (
        <Muted>Not connected.</Muted>
      )}
    </Section>
  );
}

function SetUpPanel({ address }: { address: string }) {
  const steps = useRef<HTMLOListElement>(null);
  return (
    <Dialog
      title="Set up the panel"
      trigger={<IconButton icon={Plus} label="Set up the panel" />}
      focus={steps}
    >
      {(close) => (
        <>
          <ol className={styles.steps} ref={steps} tabIndex={-1}>
            <li>
              In the schematic editor of KiCad, open <b>View</b>, <b>Panels</b>,{" "}
              <b>Remote Symbols</b> and click the gear at the top of the panel.
            </li>
            <li>
              Enter this address as <b>Metadata URL</b>, click <b>Add / Update</b> and close the
              window with <b>OK</b>:
              <CopyText text={address} label="Copy the address" />
            </li>
            <li>
              Click <b>Sign in</b> in the panel. Your browser opens and asks you to confirm.
            </li>
          </ol>
          <Actions>
            <Button look="main" onClick={close}>
              Done
            </Button>
          </Actions>
        </>
      )}
    </Dialog>
  );
}

function Connect({ version }: { version: number }) {
  const [connected, setConnected] = useState<NewComputer | null>(null);
  return (
    <Dialog
      trigger={<IconButton icon={Plus} label="Connect a computer" />}
      title={connected ? `Set up KiCad on ${connected.computer.name}` : "Connect a computer"}
      text={
        connected
          ? "The address and the file are only for this computer, and you see them only now."
          : `It needs KiCad ${version} or newer.`
      }
      onClose={() => setConnected(null)}
    >
      {(close) =>
        connected ? (
          <Steps connected={connected} close={close} />
        ) : (
          <NameForm done={setConnected} close={close} />
        )
      }
    </Dialog>
  );
}

function NameForm({ done, close }: { done: (made: NewComputer) => void; close: () => void }) {
  const form = useForm({
    initial: { name: "" },
    send: (body) => read(api.POST("/api/v1/kicad/computers", { body })),
    done,
  });
  return (
    <Form form={form} guard={false}>
      <TextField
        {...form.field("name")}
        label="Name of the computer"
        placeholder="Laptop"
        maxLength={60}
        autoFocus
      />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          Connect
        </Button>
        <Button onClick={close}>Cancel</Button>
      </Actions>
    </Form>
  );
}

/** What to do in KiCad, with the names that it uses itself. */
function Steps({ connected, close }: { connected: NewComputer; close: () => void }) {
  const steps = useRef<HTMLOListElement>(null);
  // The button that had the focus is gone.
  useEffect(() => steps.current?.focus(), []);
  return (
    <>
      <ol className={styles.steps} ref={steps} tabIndex={-1}>
        <li>
          In the project window of KiCad, open the <b>Plugin and Content Manager</b>, then{" "}
          <b>Manage…</b>, and click the plus sign. Enter this address and finish with <b>Save</b>:
          <CopyText text={connected.repository} label="Copy the address" />
        </li>
        <li>
          Choose the repository <b>PartStudio</b>. On the tab <b>Libraries</b>, click <b>Install</b>{" "}
          and then <b>Apply Pending Changes</b>.
        </li>
        <li>Close KiCad and open it again. Only then does it know the new library.</li>
        <li>
          Save this file where it can stay, because KiCad reads it at every start:
          <p className={styles.file}>
            <ExternalButton href={connected.settings_file} download>
              Download PartStudio.kicad_httplib
            </ExternalButton>
          </p>
        </li>
        <li>
          Open <b>Preferences</b>, <b>Manage Symbol Libraries…</b> and click the small arrow beside
          the folder button. Choose <b>HTTP (.kicad_httplib)</b> and then the file.
        </li>
        <li>
          In the same list, untick <b>Show</b> for <b>PCM_PartStudio</b>, so that KiCad offers only
          complete parts. Finish with <b>OK</b>.
        </li>
      </ol>
      <Actions>
        <Button look="main" onClick={close}>
          Done
        </Button>
      </Actions>
    </>
  );
}
