import { type KeyboardEvent, type PointerEvent, useId, useRef, useState } from "react";
import { api, asForm, asUpload, read } from "@/api";
import { useSession } from "@/app/session";
import { ActionDialog } from "@/ui/ActionDialog";
import { Actions, Button } from "@/ui/Button";
import { FileField } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";
import { IMAGES, useAddress } from "@/ui/images";
import { type Cut, inside, MIDDLE, moved, placed, type Size } from "./cut";
import styles from "./Portrait.module.css";

const STAGE = 224; // pixels, as wide as .stage

/** Chooses the own picture and the part of it that others see. */
export function PortraitForm({ close }: { close: () => void }) {
  const { person } = useSession();
  const form = useForm({
    initial: { picture: null as File | null, cut: MIDDLE },
    send: async ({ picture, cut }) => {
      if (!picture) throw new Error("Choose a picture first.");
      return read(
        api.POST("/api/v1/session/picture", {
          body: { picture: asUpload(picture), ...cut },
          bodySerializer: asForm,
        }),
      );
    },
    done: close,
  });
  const { picture, cut } = form.values;
  return (
    <Form form={form} guard={false}>
      <FileField
        {...form.field("picture")}
        label="New picture"
        hint="JPEG, PNG or WebP, up to 10 MB"
        accept={IMAGES}
        onChange={(file) => form.set({ picture: file, cut: MIDDLE })}
      />
      {picture && (
        <Stage picture={picture} cut={cut} onChange={(next) => form.set({ cut: next })} />
      )}
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          Save
        </Button>
        <Button onClick={close}>Cancel</Button>
        {person.picture && (
          <ActionDialog
            trigger={<Button look="quiet">Remove picture</Button>}
            title="Remove your picture?"
            text="Others see your initials again."
            button="Remove"
            bad
            reason={false}
            send={() => read(api.DELETE("/api/v1/session/picture"))}
            done={close}
          />
        )}
      </Actions>
    </Form>
  );
}

const steps: Record<string, readonly [right: number, down: number]> = {
  ArrowLeft: [-8, 0],
  ArrowRight: [8, 0],
  ArrowUp: [0, -8],
  ArrowDown: [0, 8],
};

/** The picture behind a circle. It moves with the pointer and with the arrow keys. */
function Stage({
  picture,
  cut,
  onChange,
}: {
  picture: File;
  cut: Cut;
  onChange: (cut: Cut) => void;
}) {
  const source = useAddress(picture);
  const [size, setSize] = useState<Size>();
  const last = useRef<readonly [x: number, y: number]>([0, 0]);
  const zoom = useId();

  const move = (right: number, down: number) => {
    if (size) onChange(moved(cut, size, STAGE, right, down));
  };
  const grab = (event: PointerEvent) => {
    if (!event.isPrimary) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    last.current = [event.clientX, event.clientY];
  };
  const drag = (event: PointerEvent) => {
    if (!event.isPrimary || !event.currentTarget.hasPointerCapture(event.pointerId)) return;
    move(event.clientX - last.current[0], event.clientY - last.current[1]);
    last.current = [event.clientX, event.clientY];
  };
  const press = (event: KeyboardEvent) => {
    const step = steps[event.key];
    if (!step) return;
    event.preventDefault();
    move(...step);
  };

  return (
    <div className={styles.cut}>
      {/* biome-ignore lint/a11y/useSemanticElements: it is not a set of form fields */}
      <div
        className={styles.stage}
        role="group"
        // biome-ignore lint/a11y/noNoninteractiveTabindex: the arrow keys move the picture
        tabIndex={0}
        aria-label="Position of the picture. Drag it or use the arrow keys."
        onPointerDown={grab}
        onPointerMove={drag}
        onKeyDown={press}
      >
        {source && (
          <img
            src={source}
            alt=""
            draggable={false}
            style={size && placed(cut, size, STAGE)}
            onLoad={({ currentTarget: image }) =>
              setSize([image.naturalWidth, image.naturalHeight])
            }
          />
        )}
      </div>
      <label htmlFor={zoom}>Zoom</label>
      <input
        id={zoom}
        type="range"
        min={1}
        max={4}
        step={0.01}
        value={cut.zoom}
        onChange={(event) => {
          const next = { ...cut, zoom: Number(event.target.value) };
          onChange(size ? inside(next, size) : next);
        }}
      />
    </div>
  );
}
