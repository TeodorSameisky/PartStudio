/** What the own page about KiCad and the administration have in common. */
import { api, type Computer, type KicadPackage, type PanelSignIn, read } from "@/api";
import { formatNumber } from "@/format";
import { Muted } from "@/ui/Feedback";
import { Fact } from "@/ui/Page";
import type { Column } from "@/ui/Table";
import { Day, Moment } from "@/ui/Time";
import { Disconnect } from "./Disconnect";

export const usedColumn: Column<Computer | PanelSignIn> = {
  key: "used",
  header: "Last used",
  tight: true,
  cell: ({ last_used_at }) => (last_used_at ? <Day at={last_used_at} /> : "Never"),
};

export const programColumn: Column<Computer> = {
  key: "program",
  header: "Program",
  cell: (computer) => computer.program,
};

export function DisconnectComputer({ computer, of }: { computer: Computer; of?: string }) {
  return (
    <Disconnect
      name={computer.name}
      of={of}
      send={() =>
        read(
          api.DELETE("/api/v1/kicad/computers/{computer_id}", {
            params: { path: { computer_id: computer.id } },
          }),
        )
      }
    />
  );
}

/** The panel of one person, on all of their computers. */
export function DisconnectPanel({ panel, of }: { panel: PanelSignIn; of?: string }) {
  return (
    <Disconnect
      name="the panel"
      of={of}
      send={() =>
        read(
          api.DELETE("/api/v1/connections/{connection_id}", {
            params: { path: { connection_id: panel.id } },
          }),
        )
      }
    />
  );
}

/** Symbols and footprints, as KiCad installs them. */
export function PackageFacts({ made }: { made: KicadPackage | null }) {
  if (!made) {
    return (
      <Fact name="Package">
        <Muted>None yet. The first approved symbol makes one.</Muted>
      </Fact>
    );
  }
  return (
    <>
      <Fact name="Symbols">{formatNumber(made.symbols)}</Fact>
      <Fact name="Footprints">{formatNumber(made.footprints)}</Fact>
      <Fact name="Package">
        {made.version}, <Moment at={made.made_at} />
      </Fact>
    </>
  );
}
