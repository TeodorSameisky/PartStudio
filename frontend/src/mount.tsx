import { QueryClientProvider } from "@tanstack/react-query";
import { type ReactNode, StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { ApiError, queryClient } from "@/api";
import "@/styles/base.css";

/** Fills the page: with the app, or with the panel for KiCad. */
export function mount(content: ReactNode): void {
  const root = document.getElementById("root");
  if (!root) throw new Error("The page has no place for its content.");
  createRoot(root, {
    // What the server refuses is explained on the page. Everything else is a mistake in the code.
    onCaughtError: (error) => error instanceof ApiError || console.error(error),
  }).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>{content}</QueryClientProvider>
    </StrictMode>,
  );
}
