import { LogOut } from "lucide-react";
import { IconButton } from "@/ui/Button";

/** Signing out belongs to the server, which ends the session here, not at the sign-in provider. */
export function SignOut({ token }: { token: string }) {
  return (
    <form method="post" action="/accounts/logout/">
      <input type="hidden" name="csrfmiddlewaretoken" value={token} />
      <IconButton type="submit" icon={LogOut} label="Sign out" />
    </form>
  );
}
