/**
 * The words for every value the API sends. The maps are complete by type: when the backend gets
 * a new value, the type check fails here and not in front of a person.
 */
import type {
  Currency,
  HealthTopic,
  ItemKind,
  Lifecycle,
  LineProblem,
  MpnStatus,
  OfferKind,
  ParameterKind,
  PartStatus,
  PcbFileKind,
  PriceSource,
  ReviewAction,
  Rohs,
  State,
  Step,
} from "@/api";
import type { MpnState } from "@/features/mpns/queries";
import type { Tone } from "@/ui/tone";

/** Everybody who reads an offer knows the codes. */
export const currencies: Record<Currency, string> = {
  EUR: "EUR",
  USD: "USD",
  GBP: "GBP",
  CHF: "CHF",
  CNY: "CNY",
  JPY: "JPY",
};

export const states: Record<State, string> = {
  draft: "Draft",
  in_review: "In review",
  approved: "Approved",
  rejected: "Rejected",
  discarded: "Discarded",
};

export const stateTones: Record<State, Tone> = {
  draft: "none",
  in_review: "wait",
  approved: "good",
  rejected: "bad",
  discarded: "bad",
};

export const partStatuses: Record<PartStatus, string> = {
  approved: "Approved",
  draft: "Has a draft",
  in_review: "In review",
  do_not_use: "Do not use",
  discarded: "Discarded",
};

export const mpnStatuses: Record<MpnStatus, string> = {
  unknown: "Unknown",
  preliminary: "Preliminary",
  active: "Active",
  nrnd: "Not recommended for new designs",
  last_buy: "Last time buy",
  obsolete: "Obsolete",
};

export const mpnStatusTones: Record<MpnStatus, Tone> = {
  unknown: "none",
  preliminary: "none",
  active: "good",
  nrnd: "wait",
  last_buy: "wait",
  obsolete: "bad",
};

export const lifecycles: Record<Lifecycle, string> = {
  development: "In development",
  active: "Active",
  nrnd: "Not recommended for new designs",
  last_buy: "Last time buy",
  discontinued: "Discontinued",
};

export const lifecycleTones: Record<Lifecycle, Tone> = {
  development: "none",
  active: "good",
  nrnd: "wait",
  last_buy: "wait",
  discontinued: "bad",
};

/** How far the approval of an MPN is, as a filter. "Open" means everything before the approval. */
export const mpnStates: Record<MpnState, string> = {
  open: "Not approved",
  draft: "Draft",
  in_review: "In review",
  approved: "Approved",
  discarded: "Discarded",
};

export const rohs: Record<Rohs, string> = {
  unknown: "Unknown",
  compliant: "Compliant",
  exemption: "Compliant with exemption",
  not_compliant: "Not compliant",
};

export const rohsTones: Record<Rohs, Tone> = {
  unknown: "none",
  compliant: "good",
  exemption: "wait",
  not_compliant: "bad",
};

export const pcbFileKinds: Record<PcbFileKind, string> = {
  fabrication: "PCB fabrication",
  placement: "Pick and place",
  assembly: "Assembly",
  test: "Test",
  other: "Other",
};

export const offerKinds: Record<OfferKind, string> = {
  offer: "Offer from a manufacturer or distributor",
  ems: "EMS price",
};

export const priceSources: Record<PriceSource, string> = {
  offer: "Offers for MPNs and parts",
  ems: "EMS prices",
  distributor: "Distributor prices",
};

export const parameterKinds: Record<ParameterKind, string> = {
  number: "Number",
  choice: "Choice from a list",
  text: "Text",
};

export const lineProblems: Record<LineProblem, string> = {
  no_number: "No part number",
  unknown_number: "Unknown number",
  do_not_use: "Do not use",
  not_approved: "Not approved",
  no_mpn: "No approved MPN",
  obsolete: "Every MPN is obsolete",
};

export const healthTopics: Record<HealthTopic, string> = {
  number: "Approved part number",
  mpn: "Approved MPN",
  lifecycle: "Availability",
  source: "Second source",
  rohs: "RoHS",
  checked: "Status check",
};

/** What happened, in the conversation about an approval. A comment needs no words of its own. */
export const steps: Record<Step, string> = {
  comment: "",
  asked: "Asked to review",
  unasked: "No longer asked to review",
  submitted: "Sent for approval",
  taken_back: "Taken back",
  returned: "Returned for changes",
  approved: "Approved",
  rejected: "Rejected",
  discarded: "Discarded",
  restored: "Restored",
  revoked: "Approval ended",
};

export const reviewActions: Record<ReviewAction, string> = {
  submit: "Send for approval",
  take_back: "Take back",
  approve: "Approve",
  send_back: "Return",
  discard: "Discard",
  restore: "Restore",
  revoke: "End approval",
};

/** What is reviewed: the kinds of workflows in the backend. */
export const reviewKinds: Record<string, string> = {
  mpn: "MPN",
  part_revision: "Part",
  mpn_use: "MPN of a part",
  pcb_revision: "PCB",
  cad_revision: "CAD data",
};

/** What the library has. */
export const itemKinds: Record<ItemKind, string> = {
  symbol: "Symbol",
  footprint: "Footprint",
};
