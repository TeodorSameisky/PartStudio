import { useQueryErrorResetBoundary } from "@tanstack/react-query";
import { type ErrorComponentProps, useRouter } from "@tanstack/react-router";
import { useEffect } from "react";
import { ApiError } from "@/api";
import { Actions, Button, ButtonLink } from "@/ui/Button";
import { Loading } from "@/ui/Feedback";
import { Page } from "@/ui/Page";

const titles: Record<number, string> = { 403: "Not allowed", 404: "Not found" };

/** Shown instead of a page that could not be loaded. */
export function ErrorPage({ error }: ErrorComponentProps) {
  const router = useRouter();
  const { reset } = useQueryErrorResetBoundary();
  useEffect(() => reset(), [reset]);

  // The browser is already on its way to the sign-in page.
  if (error instanceof ApiError && error.status === 401) return <Page title="Signing in…" />;

  const expected = error instanceof ApiError;
  const title = (expected && titles[error.status]) || "This page could not be loaded";
  return (
    <Page title={title} size="narrow">
      <p>{expected ? error.message : "Something in this page does not work."}</p>
      {expected && error.status >= 500 && error.requestId && (
        <p>
          Number for the administrator: <code>{error.requestId}</code>
        </p>
      )}
      <Actions>
        {!(expected && titles[error.status]) && (
          <Button look="main" onClick={() => router.invalidate()}>
            Try again
          </Button>
        )}
        <ButtonLink to="/">Go to the start page</ButtonLink>
      </Actions>
    </Page>
  );
}

export function NotFoundPage() {
  return (
    <Page title="Not found" size="narrow">
      <p>There is no page with this address.</p>
      <Actions>
        <ButtonLink to="/">Go to the start page</ButtonLink>
      </Actions>
    </Page>
  );
}

export function PendingPage() {
  return (
    <Page title="Loading">
      <Loading />
    </Page>
  );
}
