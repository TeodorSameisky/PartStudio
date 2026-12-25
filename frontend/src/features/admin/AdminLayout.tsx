import { Link, Outlet, useLocation } from "@tanstack/react-router";
import { useSession } from "@/app/session";
import { Page } from "@/ui/Page";
import { adminTabs, tabs } from "./tabs";

export function AdminLayout() {
  const session = useSession();
  const address = useLocation({ select: (location) => location.pathname });
  const open = tabs.find(([to]) => address.startsWith(to));
  return (
    <Page
      title="Administration"
      tab={open ? `${open[1]} · Administration` : "Administration"}
      tabs={adminTabs(session).map(([to, name]) => (
        <Link key={to} to={to}>
          {name}
        </Link>
      ))}
    >
      <Outlet />
    </Page>
  );
}
