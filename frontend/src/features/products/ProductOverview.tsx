import { useSuspenseQuery } from "@tanstack/react-query";
import { getRouteApi } from "@tanstack/react-router";
import { FolderGit2, Pencil, Plus, X } from "lucide-react";
import { api, type ProductBoard, type ProductDetail, type ProductPartRow, read } from "@/api";
import { PartLink, PcbLink, Pictured, RevisionLink, Sub } from "@/features/shared/Names";
import { Picture, pictureOf } from "@/features/shared/Picture";
import { formatNumber } from "@/format";
import { ActionDialog } from "@/ui/ActionDialog";
import { ExternalIcon, IconButton } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { Columns, Section } from "@/ui/Page";
import { Status } from "@/ui/Status";
import { type Column, Table } from "@/ui/Table";
import { AddBoard, AddPart, QuantityForm } from "./ContentForms";
import { productQueries } from "./queries";

const route = getRouteApi("/products/$id/");

export function ProductOverview() {
  const { id } = route.useParams();
  const { data: product } = useSuspenseQuery(productQueries.one(id));
  const content = (
    <>
      <Boards product={product} />
      <Parts product={product} />
    </>
  );
  if (!product.picture) return content;
  return <Columns facts={<Picture area="products" item={product} />}>{content}</Columns>;
}

function Boards({ product }: { product: ProductDetail }) {
  const columns: (Column<ProductBoard> | false)[] = [
    {
      key: "pcb",
      header: "PCB",
      main: true,
      cell: ({ pcb, picture, description }) => (
        <Pictured source={pictureOf("pcbs", { id: pcb.id, picture })}>
          <PcbLink pcb={pcb} />
          {description && <Sub>{description}</Sub>}
        </Pictured>
      ),
    },
    {
      key: "revision",
      header: "Revision",
      cell: (board) => <RevisionLink revision={board.revision} />,
    },
    { key: "quantity", header: "Quantity", numeric: true, cell: (board) => board.quantity },
    {
      key: "actions",
      header: "Actions",
      actions: true,
      cell: ({ id, pcb, quantity, repository_url }) => (
        <>
          {repository_url && (
            <ExternalIcon
              icon={FolderGit2}
              href={repository_url}
              target="_blank"
              rel="noreferrer"
              label={`Repository of ${pcb.name}`}
              hint="Repository"
            />
          )}
          {product.can_edit && (
            <>
              <ChangeQuantity
                name={pcb.name}
                quantity={String(quantity)}
                send={(body) =>
                  read(
                    api.PATCH("/api/v1/product-pcbs/{use_id}", {
                      params: { path: { use_id: id } },
                      body,
                    }),
                  )
                }
              />
              <Remove
                name={pcb.name}
                product={product.name}
                send={(reason) =>
                  read(
                    api.POST("/api/v1/product-pcbs/{use_id}/remove", {
                      params: { path: { use_id: id } },
                      body: { reason },
                    }),
                  )
                }
              />
            </>
          )}
        </>
      ),
    },
  ];
  return (
    <Section
      title="PCBs"
      tools={
        product.can_edit && (
          <Dialog
            trigger={<IconButton icon={Plus} label="Add a PCB" />}
            title={`Add a PCB to ${product.name}`}
          >
            {(close) => <AddBoard product={product} close={close} />}
          </Dialog>
        )
      }
    >
      <Table
        middle
        label="PCBs"
        columns={columns}
        rows={product.boards}
        rowKey={(board) => board.id}
        empty="No PCBs yet."
      />
    </Section>
  );
}

function Parts({ product }: { product: ProductDetail }) {
  const columns: (Column<ProductPartRow> | false)[] = [
    {
      key: "kpn",
      header: "Part number",
      main: true,
      cell: (part) => (
        <>
          <PartLink kpn={part.kpn} />
          {part.warning ? (
            <Sub>
              <Status tone="bad">{part.warning}</Status>
            </Sub>
          ) : (
            !part.approved && (
              <Sub>
                <Status tone="wait">Not approved</Status>
              </Sub>
            )
          )}
        </>
      ),
    },
    { key: "description", header: "Description", cell: (part) => part.description },
    {
      key: "quantity",
      header: "Quantity",
      numeric: true,
      cell: (part) => formatNumber(part.quantity),
    },
    product.can_edit && {
      key: "actions",
      header: "Actions",
      actions: true,
      cell: ({ id, kpn, quantity }) => (
        <>
          <ChangeQuantity
            name={kpn}
            quantity={quantity}
            send={(body) =>
              read(
                api.PATCH("/api/v1/product-parts/{use_id}", {
                  params: { path: { use_id: id } },
                  body,
                }),
              )
            }
          />
          <Remove
            name={kpn}
            product={product.name}
            send={(reason) =>
              read(
                api.POST("/api/v1/product-parts/{use_id}/remove", {
                  params: { path: { use_id: id } },
                  body: { reason },
                }),
              )
            }
          />
        </>
      ),
    },
  ];
  return (
    <Section
      title="Other parts"
      note="Parts that are not on a PCB, such as a heatsink or an enclosure."
      tools={
        product.can_add_parts && (
          <Dialog
            trigger={<IconButton icon={Plus} label="Add a part" />}
            title={`Add a part to ${product.name}`}
          >
            {(close) => <AddPart product={product} close={close} />}
          </Dialog>
        )
      }
    >
      <Table
        label="Other parts"
        columns={columns}
        rows={product.parts}
        rowKey={(part) => part.id}
        empty="No other parts."
      />
    </Section>
  );
}

function ChangeQuantity({
  name,
  quantity,
  send,
}: {
  name: string;
  quantity: string;
  send: (values: { quantity: string; reason: string }) => Promise<unknown>;
}) {
  return (
    <Dialog
      trigger={
        <IconButton icon={Pencil} label={`Change the quantity of ${name}`} hint="Change quantity" />
      }
      title={`Quantity of ${name}`}
    >
      {(close) => <QuantityForm quantity={quantity} send={send} close={close} />}
    </Dialog>
  );
}

function Remove({
  name,
  product,
  send,
}: {
  name: string;
  product: string;
  send: (reason: string) => Promise<unknown>;
}) {
  return (
    <ActionDialog
      trigger={<IconButton icon={X} label={`Remove ${name}`} hint="Remove" />}
      title={`Remove ${name} from ${product}?`}
      button="Remove"
      bad
      send={send}
    />
  );
}
