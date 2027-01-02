// Text and rules of the workspace screens, without DOM.
import { money } from "../lib/display-format.js";
import { stageName } from "../lib/i18n.js";

export { money, dateTime } from "../lib/display-format.js";
export { STAGES as STAGE_PT } from "../lib/i18n.js";

/** Names for stage and user ids, from GET /api/board. */
export function lookup(board) {
  const stages = new Map(board.stages.map((s) => [s.id, s]));
  const users = new Map(board.users.map((u) => [u.id, u.name]));
  return {
    stage: (id) => {
      const stage = stages.get(id);
      return stage ? stageName(stage.key, stage.name) : `stage ${id}`;
    },
    user: (id) => (id == null ? "no owner" : users.get(id) ?? `person ${id}`),
  };
}

/** One side of a proposal or event, e.g. {stage_id: 3} -> "Stage: Proposal". */
export function describeSide(side, names, currency) {
  if (!side) return "";
  const parts = [];
  if ("stage_id" in side) parts.push(`Stage: ${names.stage(side.stage_id)}`);
  if ("value_cents" in side) parts.push(`Value: ${money(side.value_cents, currency)}`);
  if ("owner_id" in side) parts.push(`Owner: ${names.user(side.owner_id)}`);
  if ("title" in side) parts.push(`Title: ${side.title}`);
  return parts.join(" · ");
}

/** Short origin and destination for the queue, translated when the line is read. */
export function queueChange(before, after, names, currency) {
  const left = shortSide(before, names, currency);
  const right = shortSide(after, names, currency);
  if (left && right) return `${left} → ${right}`;
  return right || left;
}

export function describeSuggestion(proposal, names, currency) {
  return proposal.action === "move_stage" ? `Suggested a move to ${names.stage(proposal.after.stage_id)}`
    : `Suggested a change: ${queueChange(proposal.before, proposal.after, names, currency)}`;
}

function shortSide(side, names, currency) {
  if (!side) return "";
  const parts = [];
  if ("stage_id" in side) parts.push(names.stage(side.stage_id));
  if ("value_cents" in side) parts.push(money(side.value_cents, currency));
  if ("owner_id" in side) parts.push(names.user(side.owner_id));
  if ("title" in side) parts.push(side.title);
  return parts.join(" · ");
}

/**
 * Split a message around the exact evidence quote.
 * A missing quote leaves the body whole, with nothing marked.
 */
export function splitQuote(body, quote) {
  const whole = typeof body === "string" ? body : "";
  const needle = typeof quote === "string" ? quote : "";
  if (!needle) return { before: whole, quote: "", after: "" };
  const at = whole.indexOf(needle);
  if (at < 0) return { before: whole, quote: "", after: "" };
  return { before: whole.slice(0, at), quote: needle, after: whole.slice(at + needle.length) };
}

const ACTIONS = {
  created: "Deal created", move_stage: "Stage changed", reordered: "Position in stage changed",
  set_value: "Value changed", set_owner: "Owner changed", edited: "Deal edited",
  archived: "Deal archived",
};

export function describeEvent(event, names, currency) {
  const title = (event.undoes_event_id != null ? "Undone: " : "") + (ACTIONS[event.action] ?? event.action);
  const who = event.actor === "agent" ? "Agent" : event.actor === "system" ? "System" : event.user_name || "Teammate";
  let detail = "";
  if (event.action === "created") detail = describeSide(event.after, names, currency);
  else if (["move_stage", "set_value", "set_owner", "edited"].includes(event.action)) {
    detail = `${describeSide(event.before, names, currency)} → ${describeSide(event.after, names, currency)}`;
  }
  return { title, who, detail, approved: event.proposal_id != null };
}

/** Literal evidence.quote for an event, only when the approved proposal is this deal. */
export function quoteForEvent(event, proposals, dealId) {
  if (!event || event.proposal_id == null || !Array.isArray(proposals)) return "";
  const found = proposals.find((p) => p && p.id === event.proposal_id && p.deal?.id === dealId);
  const quote = found?.evidence?.quote;
  return typeof quote === "string" ? quote : "";
}

/** The event written by an approval, and whether it was already undone. */
export function approvalEvent(events, proposalId) {
  const event = events.find((e) => e.proposal_id === proposalId);
  if (!event) return { event: null, undone: false };
  return { event, undone: events.some((e) => e.undoes_event_id === event.id) };
}

export function errorText(err) {
  const known = {
    bad_credentials: "Incorrect email or password.",
    too_many_attempts: "Too many attempts. Try again in 15 minutes.",
    expired: "This proposal expired because the deal changed.",
    already_decided: "Someone already decided this proposal.",
    not_last_event: "Only the latest change can be undone. The screen has been refreshed.",
    not_undoable: "This change cannot be undone.",
    stale_version: "Someone else changed this deal. The screen has been refreshed.",
    invalid_request: "Check the fields and try again.",
    bad_csrf: "Your session changed. Try again.",
  };
  if (known[err?.code]) return known[err.code];
  if (err?.status === 404) return "Item not found or access denied.";
  return "Unable to continue. Try again.";
}

export const percent = (ratio) =>
  ratio == null ? "no data" : new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 0 }).format(ratio);

export function duration(seconds) {
  if (seconds == null) return "no data";
  if (seconds < 60) return `${Math.round(seconds)} s`;
  const min = Math.round(seconds / 60);
  if (min < 60) return `${min} min`;
  return min % 60 ? `${Math.floor(min / 60)} h ${min % 60} min` : `${min / 60} h`;
}

export const days = (n) =>
  `${new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 }).format(n)} ${n === 1 ? "day" : "days"}`;

export function dealIdFrom(search) {
  const raw = new URLSearchParams(search).get("id");
  return raw && /^[1-9]\d{0,15}$/.test(raw) ? Number(raw) : null;
}

/** datetime-local value -> UTC ISO, or null when empty or invalid. */
export function toIso(local) {
  const d = new Date(local);
  return local && !Number.isNaN(d.getTime()) ? d.toISOString() : null;
}
