import { QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { ApiError, queryClient } from "@/api";
import { router } from "@/app/router";
import "@/styles/base.css";

// After an update of PartStudio the scripts of the old version are gone. Loading the page again
// brings the new ones. The time prevents a loop when a script really is missing.
window.addEventListener("vite:preloadError", (event) => {
  const last = Number(sessionStorage.getItem("reloaded-at"));
  if (Date.now() - last < 60_000) return;
  event.preventDefault();
  sessionStorage.setItem("reloaded-at", String(Date.now()));
  window.location.reload();
});

const root = document.getElementById("root");
if (!root) throw new Error("The page has no place for the app.");
createRoot(root, {
  // What the server refuses is explained on the page. Everything else is a mistake in the app.
  onCaughtError: (error) => error instanceof ApiError || console.error(error),
}).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
