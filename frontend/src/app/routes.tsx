/**
 * All addresses of the app. The backend also links to them (interfaces/links.py), and a test
 * compares both. What a page needs starts loading here, together with the code of the page.
 */
import type { QueryClient } from "@tanstack/react-query";
import {
  createRootRouteWithContext,
  createRoute,
  lazyRouteComponent,
  redirect,
} from "@tanstack/react-router";
import { ApiError, fromAddress, type HealthTopic, inAddress, type LineProblem } from "@/api";
import { type AuditSearch, adminQueries, type PeopleSearch } from "@/features/admin/queries";
import { adminTabs, tabs } from "@/features/admin/tabs";
import { cadQueries, type LibrarySearch } from "@/features/cad/queries";
import {
  type ManufacturerSearch,
  type MpnSearch,
  manufacturerQueries,
  mpnQueries,
} from "@/features/mpns/queries";
import {
  categoryQueries,
  organisationQueries,
  type PartSearch,
  partQueries,
  type UsageSearch,
} from "@/features/parts/queries";
import { type PcbSearch, pcbQueries, revisionQueries } from "@/features/pcbs/queries";
import { type CostSearch, priceQueries } from "@/features/pricing/queries";
import { lifecycleFilters, type ProductSearch, productQueries } from "@/features/products/queries";
import { reviewQueries } from "@/features/reviews/queries";
import {
  connectionsQuery,
  kicadQuery,
  privilegesQuery,
  securityKeysQuery,
} from "@/features/shared/queries";
import { type SustainingSearch, sustainingQueries } from "@/features/sustaining/queries";
import {
  healthTopics,
  itemKinds,
  lineProblems,
  mpnStates,
  mpnStatuses,
  partStatuses,
  priceSources,
  rohs,
} from "@/labels";
import { oneOf, page, type Search, someOf, text, texts, whole, yes, yesOrNo } from "./address";
import { Shell } from "./Shell";
import { may, sessionQuery } from "./session";

const root = createRootRouteWithContext<{ queryClient: QueryClient }>()({
  beforeLoad: async ({ context }) => ({
    session: await context.queryClient.ensureQueryData(sessionQuery),
  }),
  component: Shell,
});

const start = createRoute({
  getParentRoute: () => root,
  path: "/",
  beforeLoad: ({ context: { session } }) => {
    const works = may(session, "part.view") || may(session, "product.view");
    throw redirect({ to: works ? "/reviews" : "/account", replace: true });
  },
});

// Several pages have the same words behind the question mark.
const justPage = (raw: Search): { page?: number | undefined } => ({ page: page(raw.page) });
const textAndPage = (raw: Search): { q?: string | undefined; page?: number | undefined } => ({
  q: text(raw.q),
  page: page(raw.page),
});
const healthSearch = (raw: Search): { topic?: HealthTopic | undefined } => ({
  topic: oneOf(raw.topic, healthTopics),
});
const costSearch = (raw: Search): CostSearch => ({
  units: whole(raw.units),
  source: someOf(raw.source, priceSources),
});

// --- Reviews ----------------------------------------------------------------

const reviews = createRoute({
  getParentRoute: () => root,
  path: "/reviews",
  loader: ({ context: { queryClient } }) => queryClient.fetchQuery(reviewQueries.inbox()),
  component: lazyRouteComponent(() => import("@/features/reviews/ReviewList"), "ReviewList"),
});

const review = createRoute({
  getParentRoute: () => root,
  path: "/reviews/$kind/$id",
  loader: ({ context: { queryClient }, params: { kind, id } }) =>
    queryClient.fetchQuery(reviewQueries.panel(kind, id)),
  component: lazyRouteComponent(() => import("@/features/reviews/ReviewPage"), "ReviewPage"),
});

// --- Parts ------------------------------------------------------------------

/** Old part numbers can contain characters that have a meaning in addresses, such as a slash. */
const partNumber = {
  parse: ({ kpn }: { kpn: string }) => ({ kpn: fromAddress(kpn) }),
  stringify: ({ kpn }: { kpn: string }) => ({ kpn: inAddress(kpn) }),
};

const parts = createRoute({
  getParentRoute: () => root,
  path: "/parts",
  validateSearch: (raw: Search): PartSearch => ({
    q: text(raw.q),
    organisation: text(raw.organisation),
    category: text(raw.category),
    status: oneOf(raw.status, partStatuses),
    value: texts(raw.value),
    sort: text(raw.sort),
    page: page(raw.page),
  }),
  loaderDeps: ({ search }) => search,
  loader: ({ context: { queryClient }, deps }) => {
    void queryClient.prefetchQuery(partQueries.list(deps));
    return Promise.all([
      queryClient.fetchQuery(categoryQueries.all()),
      queryClient.fetchQuery(organisationQueries.all()),
    ]);
  },
  component: lazyRouteComponent(() => import("@/features/parts/PartList"), "PartList"),
});

const partNew = createRoute({
  getParentRoute: () => root,
  path: "/parts/new",
  validateSearch: (raw: Search): Pick<PartSearch, "category" | "organisation"> => ({
    category: text(raw.category),
    organisation: text(raw.organisation),
  }),
  loader: ({ context: { queryClient } }) =>
    Promise.all([
      queryClient.fetchQuery(categoryQueries.all()),
      queryClient.fetchQuery(organisationQueries.all()),
    ]),
  component: lazyRouteComponent(() => import("@/features/parts/PartNew"), "PartNew"),
});

const part = createRoute({
  getParentRoute: () => root,
  path: "/parts/$kpn",
  params: partNumber,
  validateSearch: (raw: Search): UsageSearch => ({
    replaced: yes(raw.replaced),
    discontinued: yes(raw.discontinued),
  }),
  loader: ({ context: { queryClient }, params: { kpn } }) => {
    void queryClient.prefetchQuery(partQueries.mpns(kpn));
    void queryClient.prefetchQuery(cadQueries.part(kpn));
    return Promise.all([
      queryClient.fetchQuery(partQueries.one(kpn)),
      queryClient.fetchQuery(organisationQueries.all()),
    ]);
  },
  component: lazyRouteComponent(() => import("@/features/parts/PartPage"), "PartPage"),
});

const partEdit = createRoute({
  getParentRoute: () => root,
  path: "/parts/$kpn/edit",
  params: partNumber,
  loader: ({ context: { queryClient }, params: { kpn } }) =>
    Promise.all([
      queryClient.fetchQuery(partQueries.draft(kpn)),
      queryClient.fetchQuery(categoryQueries.all()),
      queryClient.fetchQuery(organisationQueries.all()),
    ]),
  component: lazyRouteComponent(() => import("@/features/parts/PartEdit"), "PartEdit"),
});

const partHistory = createRoute({
  getParentRoute: () => root,
  path: "/parts/$kpn/history",
  params: partNumber,
  validateSearch: justPage,
  loader: ({ context: { queryClient }, params: { kpn } }) =>
    queryClient.fetchQuery(partQueries.revisions(kpn)),
  component: lazyRouteComponent(() => import("@/features/parts/PartHistory"), "PartHistory"),
});

/** An EDA tool that puts a number into the address as it is also writes slashes there. */
const partWithSlash = createRoute({
  getParentRoute: () => root,
  path: "/parts/$",
  // Every other address belongs to the routes above, also the one of the list.
  params: { parse: ({ _splat = "" }) => /.\/./.test(_splat) && { _splat } },
  beforeLoad: ({ params }) => {
    const kpn = fromAddress(params._splat);
    throw redirect({ to: "/parts/$kpn", params: { kpn }, replace: true });
  },
});

// --- MPNs and manufacturers -----------------------------------------------------

const mpns = createRoute({
  getParentRoute: () => root,
  path: "/mpns",
  validateSearch: (raw: Search): MpnSearch => ({
    q: text(raw.q),
    state: oneOf(raw.state, mpnStates),
    status: oneOf(raw.status, mpnStatuses),
    rohs: oneOf(raw.rohs, rohs),
    custom_made: yesOrNo(raw.custom_made),
    due: yes(raw.due),
    page: page(raw.page),
  }),
  loaderDeps: ({ search }) => search,
  loader: ({ context: { queryClient }, deps }) => queryClient.prefetchQuery(mpnQueries.list(deps)),
  component: lazyRouteComponent(() => import("@/features/mpns/MpnList"), "MpnList"),
});

const mpnNew = createRoute({
  getParentRoute: () => root,
  path: "/mpns/new",
  // The number of a part, if the MPN is for that part.
  validateSearch: (raw: Search): { mpn?: string | undefined; part?: string | undefined } => ({
    mpn: text(raw.mpn),
    part: text(raw.part),
  }),
  loaderDeps: ({ search: { part } }) => ({ part }),
  loader: ({ context: { queryClient }, deps: { part } }) =>
    part && queryClient.fetchQuery(partQueries.one(part)),
  component: lazyRouteComponent(() => import("@/features/mpns/MpnForm"), "MpnNew"),
});

const mpn = createRoute({
  getParentRoute: () => root,
  path: "/mpns/$id",
  loader: ({ context: { queryClient }, params: { id } }) =>
    queryClient.fetchQuery(mpnQueries.one(id)),
  component: lazyRouteComponent(() => import("@/features/mpns/MpnPage"), "MpnPage"),
});

const mpnEdit = createRoute({
  getParentRoute: () => root,
  path: "/mpns/$id/edit",
  loader: ({ context: { queryClient }, params: { id } }) =>
    queryClient.fetchQuery(mpnQueries.one(id)),
  component: lazyRouteComponent(() => import("@/features/mpns/MpnForm"), "MpnEdit"),
});

const mpnHistory = createRoute({
  getParentRoute: () => root,
  path: "/mpns/$id/history",
  validateSearch: justPage,
  loader: ({ context: { queryClient }, params: { id } }) =>
    queryClient.fetchQuery(mpnQueries.one(id)),
  component: lazyRouteComponent(() => import("@/features/mpns/MpnHistory"), "MpnHistory"),
});

const manufacturers = createRoute({
  getParentRoute: () => root,
  path: "/manufacturers",
  validateSearch: (raw: Search): ManufacturerSearch => textAndPage(raw),
  loaderDeps: ({ search }) => search,
  loader: ({ context: { queryClient }, deps }) =>
    queryClient.prefetchQuery(manufacturerQueries.list(deps)),
  component: lazyRouteComponent(
    () => import("@/features/mpns/ManufacturerList"),
    "ManufacturerList",
  ),
});

const manufacturer = createRoute({
  getParentRoute: () => root,
  path: "/manufacturers/$id",
  loader: ({ context: { queryClient }, params: { id } }) =>
    queryClient.fetchQuery(manufacturerQueries.one(id)),
  component: lazyRouteComponent(
    () => import("@/features/mpns/ManufacturerPage"),
    "ManufacturerPage",
  ),
});

// --- CAD data -------------------------------------------------------------------

const library = createRoute({
  getParentRoute: () => root,
  path: "/library",
  validateSearch: (raw: Search): LibrarySearch => ({
    q: text(raw.q),
    kind: oneOf(raw.kind, itemKinds),
    unused: yes(raw.unused),
    page: page(raw.page),
  }),
  loaderDeps: ({ search }) => search,
  loader: ({ context: { queryClient }, deps }) =>
    queryClient.prefetchQuery(cadQueries.library(deps)),
  component: lazyRouteComponent(() => import("@/features/cad/LibraryList"), "LibraryList"),
});

const libraryItem = createRoute({
  getParentRoute: () => root,
  path: "/library/$id",
  validateSearch: justPage,
  loader: ({ context: { queryClient }, params: { id } }) =>
    queryClient.fetchQuery(cadQueries.item(id)),
  component: lazyRouteComponent(() => import("@/features/cad/LibraryItem"), "LibraryItem"),
});

// --- Products -------------------------------------------------------------------

const products = createRoute({
  getParentRoute: () => root,
  path: "/products",
  validateSearch: (raw: Search): ProductSearch => ({
    q: text(raw.q),
    lifecycle: oneOf(raw.lifecycle, lifecycleFilters),
    tag: texts(raw.tag),
    page: page(raw.page),
  }),
  loaderDeps: ({ search }) => search,
  loader: ({ context: { queryClient }, deps }) => {
    void queryClient.prefetchQuery(productQueries.list(deps));
    return queryClient.fetchQuery(productQueries.tags());
  },
  component: lazyRouteComponent(() => import("@/features/products/ProductList"), "ProductList"),
});

const productNew = createRoute({
  getParentRoute: () => root,
  path: "/products/new",
  loader: ({ context: { queryClient } }) => queryClient.fetchQuery(productQueries.tags()),
  component: lazyRouteComponent(() => import("@/features/products/ProductForm"), "ProductNew"),
});

const productEdit = createRoute({
  getParentRoute: () => root,
  path: "/products/$id/edit",
  loader: ({ context: { queryClient }, params: { id } }) =>
    queryClient.fetchQuery(productQueries.one(id)),
  component: lazyRouteComponent(() => import("@/features/products/ProductForm"), "ProductEdit"),
});

const product = createRoute({
  getParentRoute: () => root,
  path: "/products/$id",
  loader: ({ context: { queryClient }, params: { id } }) =>
    queryClient.fetchQuery(productQueries.one(id)),
  component: lazyRouteComponent(() => import("@/features/products/ProductLayout"), "ProductLayout"),
});

const productOverview = createRoute({
  getParentRoute: () => product,
  path: "/",
  component: lazyRouteComponent(
    () => import("@/features/products/ProductOverview"),
    "ProductOverview",
  ),
});

const productHealth = createRoute({
  getParentRoute: () => product,
  path: "/health",
  validateSearch: healthSearch,
  component: lazyRouteComponent(() => import("@/features/products/ProductTabs"), "ProductHealth"),
});

const productCost = createRoute({
  getParentRoute: () => product,
  path: "/cost",
  validateSearch: costSearch,
  component: lazyRouteComponent(() => import("@/features/products/ProductTabs"), "ProductCost"),
});

const productHistory = createRoute({
  getParentRoute: () => product,
  path: "/history",
  validateSearch: justPage,
  component: lazyRouteComponent(() => import("@/features/products/ProductTabs"), "ProductHistory"),
});

// --- PCBs and their revisions ---------------------------------------------------

const pcbs = createRoute({
  getParentRoute: () => root,
  path: "/pcbs",
  validateSearch: (raw: Search): PcbSearch => textAndPage(raw),
  loaderDeps: ({ search }) => search,
  loader: ({ context: { queryClient }, deps }) => queryClient.prefetchQuery(pcbQueries.list(deps)),
  component: lazyRouteComponent(() => import("@/features/pcbs/PcbList"), "PcbList"),
});

const pcbNew = createRoute({
  getParentRoute: () => root,
  path: "/pcbs/new",
  component: lazyRouteComponent(() => import("@/features/pcbs/PcbForm"), "PcbNew"),
});

const pcb = createRoute({
  getParentRoute: () => root,
  path: "/pcbs/$id",
  loader: ({ context: { queryClient }, params: { id } }) =>
    queryClient.fetchQuery(pcbQueries.one(id)),
  component: lazyRouteComponent(() => import("@/features/pcbs/PcbPage"), "PcbPage"),
});

const pcbEdit = createRoute({
  getParentRoute: () => root,
  path: "/pcbs/$id/edit",
  loader: ({ context: { queryClient }, params: { id } }) =>
    queryClient.fetchQuery(pcbQueries.one(id)),
  component: lazyRouteComponent(() => import("@/features/pcbs/PcbForm"), "PcbEdit"),
});

const pcbHistory = createRoute({
  getParentRoute: () => root,
  path: "/pcbs/$id/history",
  validateSearch: justPage,
  loader: ({ context: { queryClient }, params: { id } }) =>
    queryClient.fetchQuery(pcbQueries.one(id)),
  component: lazyRouteComponent(() => import("@/features/pcbs/PcbPage"), "PcbHistory"),
});

const revision = createRoute({
  getParentRoute: () => root,
  path: "/pcb-revisions/$id",
  loader: ({ context: { queryClient }, params: { id } }) =>
    queryClient.fetchQuery(revisionQueries.one(id)),
  component: lazyRouteComponent(() => import("@/features/pcbs/RevisionLayout"), "RevisionLayout"),
});

const bom = createRoute({
  getParentRoute: () => revision,
  path: "/",
  validateSearch: (raw: Search): { problem?: LineProblem | undefined } => ({
    problem: oneOf(raw.problem, lineProblems),
  }),
  loader: ({ context: { queryClient }, params: { id } }) =>
    queryClient.prefetchQuery(revisionQueries.bom(id)),
  component: lazyRouteComponent(() => import("@/features/pcbs/BomTab"), "BomTab"),
});

const revisionHealth = createRoute({
  getParentRoute: () => revision,
  path: "/health",
  validateSearch: healthSearch,
  component: lazyRouteComponent(() => import("@/features/pcbs/RevisionTabs"), "RevisionHealth"),
});

const revisionCost = createRoute({
  getParentRoute: () => revision,
  path: "/cost",
  validateSearch: costSearch,
  component: lazyRouteComponent(() => import("@/features/pcbs/RevisionTabs"), "RevisionCost"),
});

const revisionFiles = createRoute({
  getParentRoute: () => revision,
  path: "/files",
  component: lazyRouteComponent(() => import("@/features/pcbs/RevisionTabs"), "RevisionFiles"),
});

const revisionChanges = createRoute({
  getParentRoute: () => revision,
  path: "/changes",
  validateSearch: (raw: Search): { base?: string | undefined } => ({ base: text(raw.base) }),
  component: lazyRouteComponent(() => import("@/features/pcbs/RevisionTabs"), "RevisionChanges"),
});

const revisionDownloads = createRoute({
  getParentRoute: () => revision,
  path: "/downloads",
  component: lazyRouteComponent(() => import("@/features/pcbs/RevisionTabs"), "RevisionDownloads"),
});

// --- Prices and sustaining ------------------------------------------------------

const offer = createRoute({
  getParentRoute: () => root,
  path: "/offers/$id",
  validateSearch: justPage,
  loader: ({ context: { queryClient }, params: { id } }) =>
    queryClient.fetchQuery(priceQueries.offer(id)),
  component: lazyRouteComponent(() => import("@/features/pricing/OfferPage"), "OfferPage"),
});

const priceListNew = createRoute({
  getParentRoute: () => root,
  path: "/price-lists/new",
  component: lazyRouteComponent(() => import("@/features/pricing/PriceListNew"), "PriceListNew"),
});

const sustaining = createRoute({
  getParentRoute: () => root,
  path: "/sustaining",
  validateSearch: (raw: Search): SustainingSearch => ({
    risk: page(raw.risk),
    missing: page(raw.missing),
    lists: page(raw.lists),
  }),
  loader: ({ context: { queryClient } }) =>
    queryClient.prefetchQuery(sustainingQueries.checksDue()),
  component: lazyRouteComponent(
    () => import("@/features/sustaining/SustainingPage"),
    "SustainingPage",
  ),
});

// --- Search and account ---------------------------------------------------------

const search = createRoute({
  getParentRoute: () => root,
  path: "/search",
  validateSearch: (raw: Search): { q?: string | undefined } => ({ q: text(raw.q) }),
  component: lazyRouteComponent(() => import("@/features/search/SearchPage"), "SearchPage"),
});

const account = createRoute({
  getParentRoute: () => root,
  path: "/account",
  loader: ({ context: { queryClient, session } }) =>
    Promise.all([
      queryClient.fetchQuery(privilegesQuery),
      session.emergency && queryClient.fetchQuery(securityKeysQuery),
    ]),
  component: lazyRouteComponent(() => import("@/features/account/AccountPage"), "AccountPage"),
});

const ownKicad = createRoute({
  getParentRoute: () => root,
  path: "/account/kicad",
  loader: ({ context: { queryClient } }) => queryClient.fetchQuery(kicadQuery),
  component: lazyRouteComponent(() => import("@/features/account/Kicad"), "Kicad"),
});

const ownClients = createRoute({
  getParentRoute: () => root,
  path: "/account/ai-clients",
  loader: ({ context: { queryClient } }) => queryClient.fetchQuery(connectionsQuery),
  component: lazyRouteComponent(() => import("@/features/account/AiClients"), "AiClients"),
});

// --- Administration -------------------------------------------------------------

const admin = createRoute({
  getParentRoute: () => root,
  path: "/admin",
  beforeLoad: ({ context: { session }, location }) => {
    const wanted = tabs.find(([to]) => location.pathname.startsWith(to));
    if (wanted ? !may(session, wanted[2]) : adminTabs(session).length === 0) {
      throw new ApiError({ status: 403, title: "Only administrators can open this page." });
    }
  },
  component: lazyRouteComponent(() => import("@/features/admin/AdminLayout"), "AdminLayout"),
});

const adminStart = createRoute({
  getParentRoute: () => admin,
  path: "/",
  beforeLoad: ({ context: { session } }) => {
    throw redirect({ to: adminTabs(session)[0]?.[0] ?? "/account", replace: true });
  },
});

const people = createRoute({
  getParentRoute: () => admin,
  path: "/people",
  validateSearch: (raw: Search): PeopleSearch => textAndPage(raw),
  component: lazyRouteComponent(() => import("@/features/admin/People"), "PeopleTab"),
});

const roles = createRoute({
  getParentRoute: () => admin,
  path: "/roles",
  loader: ({ context: { queryClient } }) => queryClient.fetchQuery(adminQueries.roles()),
  component: lazyRouteComponent(() => import("@/features/admin/Roles"), "RolesTab"),
});

const groups = createRoute({
  getParentRoute: () => admin,
  path: "/groups",
  loader: ({ context: { queryClient } }) => queryClient.fetchQuery(adminQueries.groups()),
  component: lazyRouteComponent(() => import("@/features/admin/Roles"), "GroupsTab"),
});

const categories = createRoute({
  getParentRoute: () => admin,
  path: "/categories",
  loader: ({ context: { queryClient } }) => queryClient.fetchQuery(categoryQueries.all()),
  component: lazyRouteComponent(() => import("@/features/admin/Categories"), "CategoriesTab"),
});

const organisations = createRoute({
  getParentRoute: () => admin,
  path: "/organisations",
  loader: ({ context: { queryClient } }) => queryClient.fetchQuery(organisationQueries.all()),
  component: lazyRouteComponent(() => import("@/features/admin/Organisations"), "OrganisationsTab"),
});

const kicad = createRoute({
  getParentRoute: () => admin,
  path: "/kicad",
  loader: ({ context: { queryClient } }) => queryClient.fetchQuery(adminQueries.kicad()),
  component: lazyRouteComponent(() => import("@/features/admin/KicadTab"), "KicadTab"),
});

const clients = createRoute({
  getParentRoute: () => admin,
  path: "/ai-clients",
  loader: ({ context: { queryClient } }) => queryClient.fetchQuery(adminQueries.clients()),
  component: lazyRouteComponent(() => import("@/features/admin/ClientsTab"), "ClientsTab"),
});

const providers = createRoute({
  getParentRoute: () => admin,
  path: "/price-providers",
  loader: ({ context: { queryClient } }) => queryClient.fetchQuery(adminQueries.providers()),
  component: lazyRouteComponent(() => import("@/features/admin/PriceTabs"), "ProvidersTab"),
});

const currency = createRoute({
  getParentRoute: () => admin,
  path: "/currency",
  loader: ({ context: { queryClient } }) => queryClient.fetchQuery(adminQueries.rates()),
  component: lazyRouteComponent(() => import("@/features/admin/PriceTabs"), "CurrencyTab"),
});

const jobs = createRoute({
  getParentRoute: () => admin,
  path: "/jobs",
  loader: ({ context: { queryClient } }) => queryClient.fetchQuery(adminQueries.jobs()),
  component: lazyRouteComponent(() => import("@/features/admin/JobsTab"), "JobsTab"),
});

const auditLog = createRoute({
  getParentRoute: () => admin,
  path: "/audit-log",
  validateSearch: (raw: Search): AuditSearch => ({
    q: text(raw.q),
    person: text(raw.person),
    system: yes(raw.system),
    ai: yes(raw.ai),
    area: text(raw.area),
    first: text(raw.first),
    last: text(raw.last),
    page: page(raw.page),
  }),
  loader: ({ context: { queryClient } }) => queryClient.fetchQuery(adminQueries.eventFilters()),
  component: lazyRouteComponent(() => import("@/features/admin/AuditTab"), "AuditTab"),
});

const person = createRoute({
  getParentRoute: () => root,
  path: "/admin/people/$id",
  loader: ({ context: { queryClient }, params: { id } }) =>
    queryClient.fetchQuery(adminQueries.person(id)),
  component: lazyRouteComponent(() => import("@/features/admin/People"), "PersonPage"),
});

const roleNew = createRoute({
  getParentRoute: () => root,
  path: "/admin/roles/new",
  component: lazyRouteComponent(() => import("@/features/admin/Roles"), "RoleNew"),
});

const role = createRoute({
  getParentRoute: () => root,
  path: "/admin/roles/$id",
  loader: ({ context: { queryClient }, params: { id } }) =>
    queryClient.fetchQuery(adminQueries.role(id)),
  component: lazyRouteComponent(() => import("@/features/admin/Roles"), "RolePage"),
});

const categoryNew = createRoute({
  getParentRoute: () => root,
  path: "/admin/categories/new",
  component: lazyRouteComponent(() => import("@/features/admin/CategoryForm"), "CategoryNew"),
});

const category = createRoute({
  getParentRoute: () => root,
  path: "/admin/categories/$code",
  loader: ({ context: { queryClient }, params: { code } }) =>
    queryClient.fetchQuery(categoryQueries.one(code)),
  component: lazyRouteComponent(() => import("@/features/admin/CategoryPage"), "CategoryPage"),
});

const organisation = createRoute({
  getParentRoute: () => root,
  path: "/admin/organisations/$id",
  loader: ({ context: { queryClient }, params: { id } }) =>
    Promise.all([
      queryClient.fetchQuery(organisationQueries.one(id)),
      queryClient.fetchQuery(categoryQueries.all()),
    ]),
  component: lazyRouteComponent(() => import("@/features/admin/Organisations"), "OrganisationPage"),
});

export const routeTree = root.addChildren([
  start,
  reviews,
  review,
  parts,
  partNew,
  part,
  partEdit,
  partHistory,
  partWithSlash,
  mpns,
  mpnNew,
  mpn,
  mpnEdit,
  mpnHistory,
  manufacturers,
  manufacturer,
  library,
  libraryItem,
  products,
  productNew,
  productEdit,
  product.addChildren([productOverview, productHealth, productCost, productHistory]),
  pcbs,
  pcbNew,
  pcb,
  pcbEdit,
  pcbHistory,
  revision.addChildren([
    bom,
    revisionHealth,
    revisionCost,
    revisionFiles,
    revisionChanges,
    revisionDownloads,
  ]),
  offer,
  priceListNew,
  sustaining,
  search,
  account,
  ownKicad,
  ownClients,
  admin.addChildren([
    adminStart,
    people,
    roles,
    groups,
    categories,
    organisations,
    providers,
    currency,
    kicad,
    clients,
    jobs,
    auditLog,
  ]),
  person,
  roleNew,
  role,
  categoryNew,
  category,
  organisation,
]);
