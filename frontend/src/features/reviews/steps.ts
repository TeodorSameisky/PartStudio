/** The steps of an approval, for the review page and for every other page that offers one. */
import { api, asForm, asUpload, type ReviewAction, read } from "@/api";

/** What is reviewed, in the version that the person has seen. */
interface Subject {
  kind: string;
  id: string;
  version: number;
}

/** What somebody says about it. */
interface Said {
  text?: string;
  images?: File[];
}

export function sendStep(
  { kind, id, version }: Subject,
  action: ReviewAction,
  { text = "", images = [], to }: Said & { to?: string } = {},
) {
  return read(
    api.POST("/api/v1/reviews/{kind}/{subject_id}/steps", {
      params: { path: { kind, subject_id: id } },
      body: { action, version, text, to: to || null, images: images.map(asUpload) },
      bodySerializer: asForm,
    }),
  );
}

export function sendComment({ kind, id }: Subject, { text = "", images = [] }: Said) {
  return read(
    api.POST("/api/v1/reviews/{kind}/{subject_id}/comments", {
      params: { path: { kind, subject_id: id } },
      body: { text, images: images.map(asUpload) },
      bodySerializer: asForm,
    }),
  );
}
