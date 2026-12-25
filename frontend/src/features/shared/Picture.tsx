import { ImagePlus, Images } from "lucide-react";
import { api, asForm, asUpload, read } from "@/api";
import { ActionDialog } from "@/ui/ActionDialog";
import { Actions, Button, IconButton } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { FileField } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";
import { IMAGES } from "@/ui/images";
import styles from "./Picture.module.css";

type Area = "products" | "pcbs";

interface Pictured {
  id: string;
  name: string;
  picture: string | null;
}

/** The picture is part of the address, so a new one is shown at once and an old one is kept. */
export function pictureOf(area: Area, item: Omit<Pictured, "name">, small = true): string | null {
  if (!item.picture) return null;
  return `/api/v1/${area}/${item.id}/picture?v=${item.picture}${small ? "&small=true" : ""}`;
}

export function Picture({ area, item }: { area: Area; item: Pictured }) {
  const source = pictureOf(area, item, false);
  if (!source) return null;
  return (
    <a href={source} target="_blank" rel="noreferrer" className={styles.frame}>
      <img src={source} alt={`${item.name}, open in full size`} />
    </a>
  );
}

/** An icon that opens a window to choose another picture, or to remove it. */
export function ChangePicture({ area, item }: { area: Area; item: Pictured }) {
  const label = item.picture ? "Change the picture" : "Add a picture";
  return (
    <Dialog
      trigger={<IconButton icon={item.picture ? Images : ImagePlus} label={label} />}
      title={`Picture of ${item.name}`}
    >
      {(close) => <PictureForm area={area} item={item} close={close} />}
    </Dialog>
  );
}

function PictureForm({ area, item, close }: { area: Area; item: Pictured; close: () => void }) {
  const form = useForm({
    initial: { picture: null as File | null },
    send: async ({ picture }) => {
      if (!picture) throw new Error("Choose a picture first.");
      const upload = { body: { picture: asUpload(picture) }, bodySerializer: asForm };
      await (area === "products"
        ? read(
            api.POST("/api/v1/products/{product_id}/picture", {
              params: { path: { product_id: item.id } },
              ...upload,
            }),
          )
        : read(
            api.POST("/api/v1/pcbs/{pcb_id}/picture", {
              params: { path: { pcb_id: item.id } },
              ...upload,
            }),
          ));
    },
    done: close,
  });
  return (
    <Form form={form} guard={false}>
      <FileField
        {...form.field("picture")}
        label="New picture"
        hint="JPEG, PNG or WebP, up to 10 MB"
        accept={IMAGES}
      />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          Save
        </Button>
        <Button onClick={close}>Cancel</Button>
        {item.picture && (
          <ActionDialog
            trigger={<Button look="quiet">Remove picture</Button>}
            title="Remove the picture?"
            button="Remove"
            bad
            reason={false}
            send={() =>
              area === "products"
                ? read(
                    api.DELETE("/api/v1/products/{product_id}/picture", {
                      params: { path: { product_id: item.id } },
                    }),
                  )
                : read(
                    api.DELETE("/api/v1/pcbs/{pcb_id}/picture", {
                      params: { path: { pcb_id: item.id } },
                    }),
                  )
            }
            done={close}
          />
        )}
      </Actions>
    </Form>
  );
}
