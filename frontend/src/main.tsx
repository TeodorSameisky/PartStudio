import { RouterProvider } from "@tanstack/react-router";
import { whenSignedOut } from "@/api";
import { router } from "@/app/router";
import { goToSignIn } from "@/app/session";
import { mount } from "@/mount";

// After an update of PartStudio the scripts of the old version are gone. Loading the page again
// brings the new ones. The time prevents a loop when a script really is missing.
window.addEventListener("vite:preloadError", (event) => {
  const last = Number(sessionStorage.getItem("reloaded-at"));
  if (Date.now() - last < 60_000) return;
  event.preventDefault();
  sessionStorage.setItem("reloaded-at", String(Date.now()));
  window.location.reload();
});

whenSignedOut(goToSignIn);
mount(<RouterProvider router={router} />);
