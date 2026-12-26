import type { Session } from "@/api";
import { may } from "@/app/session";

export const tabs = [
  ["/admin/people", "People", "user.manage"],
  ["/admin/roles", "Roles", "user.manage"],
  ["/admin/groups", "Groups", "user.manage"],
  ["/admin/categories", "Categories", "category.manage"],
  ["/admin/organisations", "Organisations", "kpn.manage"],
  ["/admin/price-providers", "Price providers", "price.manage"],
  ["/admin/exchange-rates", "Exchange rates", "price.manage"],
  ["/admin/kicad", "KiCad", "user.manage"],
  ["/admin/ai-clients", "AI clients", "user.manage"],
  ["/admin/jobs", "Jobs", "user.manage"],
  ["/admin/audit-log", "Audit log", "audit.view"],
] as const;

/** The tabs of the administration that this person may open. */
export function adminTabs(session: Session) {
  return tabs.filter(([, , privilege]) => may(session, privilege));
}
