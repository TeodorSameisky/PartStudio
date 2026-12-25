import { Download, X } from "lucide-react";
import { api, type PcbFileInfo, type PcbRevisionDetail, read } from "@/api";
import { formatSize } from "@/format";
import { pcbFileKinds } from "@/labels";
import { ActionDialog } from "@/ui/ActionDialog";
import { ExternalIcon, IconButton } from "@/ui/Button";
import { type Column, Table } from "@/ui/Table";

/** The manufacturing files of a revision. */
export function Files({
  revision,
  editable = false,
}: {
  revision: PcbRevisionDetail;
  editable?: boolean;
}) {
  const columns: (Column<PcbFileInfo> | false)[] = [
    { key: "name", header: "File", main: true, cell: (file) => file.name },
    { key: "kind", header: "Kind", cell: (file) => pcbFileKinds[file.kind] },
    {
      key: "size",
      header: "Size",
      numeric: true,
      tight: true,
      cell: (file) => formatSize(file.size),
    },
    (revision.can_download || editable) && {
      key: "actions",
      header: "Actions",
      actions: true,
      cell: (file) => (
        <>
          {revision.can_download && (
            <ExternalIcon
              icon={Download}
              href={`/api/v1/pcb-files/${file.id}`}
              download
              label={`Download ${file.name}`}
              hint="Download"
            />
          )}
          {editable && <RemoveFile file={file} />}
        </>
      ),
    },
  ];
  return (
    <Table
      label="Files"
      columns={columns}
      rows={revision.files}
      rowKey={(file) => file.id}
      empty="No files yet."
    />
  );
}

function RemoveFile({ file }: { file: PcbFileInfo }) {
  return (
    <ActionDialog
      trigger={<IconButton icon={X} label={`Remove ${file.name}`} hint="Remove" />}
      title={`Remove ${file.name}?`}
      text="It is removed from this draft only."
      button="Remove"
      bad
      reason={false}
      send={() =>
        read(api.DELETE("/api/v1/pcb-files/{file_id}", { params: { path: { file_id: file.id } } }))
      }
    />
  );
}
