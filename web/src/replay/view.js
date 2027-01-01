// Turns one recorded step into the screen the app would show.
// Names, money, stage keys and quotes come from the recording. Nothing is copied from a picture.

import { STEP_IDS } from "./check.js";

const COPY = {
  fiction: "Fictional data",
  recorded: "Recorded reply, no AI",
  prev: "Previous",
  next: "Next",
  restart: "Restart",
  empty: "No conversation yet.",
  noName: "No name",
  customer: "Customer",
  agent: "Agent",
  user: "Person",
  excerpt: "Cited excerpt",
  source: "Source",
  sources: "Sources",
  move_stage: "Move stage",
  set_value: "Change value",
  set_owner: "Change owner",
  initial: "Start",
  ready_message: "Message",
  sourced_reply: "Sourced reply",
  suggestion: "Suggestion",
  approval: "Approval",
  stage_changed: "Stage changed",
  undo: "Undo",
  restartStep: "Restart",
  board: "Board",
  conversation: "Conversations",
  approvals: "Approvals",
  simulator: "WhatsApp simulator",
  pending: "1 to approve",
  approved: "Approved",
  waiting: "Pending",
  openFilter: "Open",
};

const SCREEN = {
  initial: "board",
  ready_message: "conversation",
  sourced_reply: "conversation",
  suggestion: "conversation",
  approval: "approval",
  stage_changed: "board",
  undo: "board",
  restart: "board",
};

function line(key) {
  return COPY[key];
}

export function formatMoney(cents, currency) {
  const value = Number(cents) / 100;
  try {
    return new Intl.NumberFormat("en", {
      style: "currency",
      currency: currency || "USD",
    }).format(value);
  } catch {
    return `${cents} ${currency || ""}`.trim();
  }
}

export function keyStep(key, index, total) {
  if (key === "ArrowRight") return Math.min(total - 1, index + 1);
  if (key === "ArrowLeft") return Math.max(0, index - 1);
  if (key === "Home") return 0;
  if (key === "End") return Math.max(0, total - 1);
  return index;
}

// A one-letter placeholder such as the fixture stage "n" is not a stage name.
export function dealSubtitle(title, stage) {
  const name = String(title ?? "").trim();
  const label = String(stage ?? "").trim();
  const show = label.length > 1 && !label.startsWith("stage:");
  if (name && show) return `${name} · ${label}`;
  return name || (show ? label : "");
}

function authorLabel(author) {
  if (author === "customer" || author === "agent" || author === "user") return line(author);
  return String(author ?? "");
}

function initials(name) {
  const parts = String(name ?? "").trim().split(/\s+/).filter(Boolean);
  const first = parts[0]?.[0] ?? "";
  const last = parts.length > 1 ? parts[parts.length - 1][0] : "";
  return (first + last).toUpperCase();
}

function boardsOf(step) {
  return step?.state?.board ?? { stages: [], users: [] };
}

function dealOf(step) {
  return step?.state?.deal?.deal ?? null;
}

function stageById(steps, id) {
  for (const step of steps) {
    const found = (step?.state?.board?.stages ?? []).find((stage) => stage.id === id);
    if (found) return found;
  }
  return null;
}

function stageLabel(steps, id, stageName) {
  const stage = stageById(steps, id);
  if (!stage) return "";
  return stageName(stage.key ?? "", stage.name ?? "");
}

function fill(template, bits) {
  return template.replace(/\{(\w+)\}/g, (_, key) => bits[key] ?? "");
}

function changeCopy(stepId, bits) {
  const en = {
    initial: "{name} is in {stage}.",
    ready_message: "The recorded message arrived.",
    sourced_reply: bits.source ? "The reply shows the source {source}." : "The recorded reply is in the conversation.",
    suggestion: "A proposal is waiting.",
    approval: bits.before && bits.after ? "Approved: {before} → {after}." : "The proposal was approved.",
    stage_changed: "{name} moved to {stage}.",
    undo: "{name} is back in {stage}.",
    restart: "The recording is back at the start.",
  };
  return fill(en[stepId], bits);
}

/**
 * @param {object} recording a recording checkRecording already accepted
 * @param {number} index
 * @param {string} [_lang] older callers still pass a language; the replay is English only
 * @param {(key: string, fallback?: string) => string} stageName
 */
export function present(recording, index, _lang, stageName) {
  const step = recording.steps[index];
  const previous = index > 0 ? recording.steps[index - 1] : null;
  const state = step?.state ?? {};
  const deal = dealOf(step);
  const board = boardsOf(step);
  const stages = board.stages ?? [];
  const stage = deal ? stages.find((item) => item.id === deal.stage_id) ?? stageById([previous], deal.stage_id) : null;
  const name = deal?.contact?.name?.trim() || "";
  const screen = SCREEN[step.id] ?? "board";
  const previousIds = new Set((previous?.state?.messages ?? []).map((message) => message.id));
  const previousStage = dealOf(previous)?.stage_id;

  const messages = (state.messages ?? []).map((message) => ({
    id: message.id,
    author: authorLabel(message.author),
    kind: message.author,
    recorded: message.author === "agent",
    changed: !previousIds.has(message.id) || (step.id === "sourced_reply" && (message.sources ?? []).length > 0),
    body: message.body ?? "",
    sources: (message.sources ?? []).map((source) => ({
      id: source.chunk_id,
      title: source.document_title ?? "",
      quote: source.quote ?? "",
    })),
  }));

  const seen = [step, previous].filter(Boolean);
  const rawProposals = (state.proposals ?? []).length ? state.proposals : (step.id === "approval" ? previous?.state?.proposals ?? [] : []);
  const proposals = rawProposals.map((proposal) => ({
    id: proposal.id,
    action: COPY[proposal.action] ? line(proposal.action) : String(proposal.action ?? ""),
    quote: proposal.evidence?.quote ?? "",
    body: proposal.evidence?.body ?? proposal.evidence?.quote ?? "",
    status: step.id === "approval" && !(state.proposals ?? []).length ? "approved" : (proposal.status ?? "pending"),
    name: proposal.deal?.contact?.name ?? name,
    title: proposal.deal?.title ?? deal?.title ?? "",
    before: stageLabel(seen, proposal.before?.stage_id, stageName),
    after: stageLabel(seen, proposal.after?.stage_id, stageName),
  }));

  const focusId = deal?.id ?? null;
  const shown = stages.map((item) => ({
    id: item.id,
    key: item.key ?? "",
    name: stageName(item.key ?? "", item.name ?? ""),
    kind: item.kind ?? "open",
    count: (item.deals ?? []).length,
    total: formatMoney(item.total_cents ?? 0, deal?.currency),
    focus: deal ? item.id === deal.stage_id : false,
    deals: (item.deals ?? []).map((card) => ({
      id: card.id,
      name: card.contact?.name?.trim() || line("noName"),
      initials: initials(card.contact?.name),
      title: card.title ?? "",
      money: formatMoney(card.value_cents, card.currency || deal?.currency),
      pending: Number(card.pending_proposals) > 0,
      changed: card.id === focusId && (step.id === "initial" || step.id === "restart" || step.id === "stage_changed" || card.stage_id !== previousStage),
    })).sort((left, right) => Number(right.changed) - Number(left.changed)),
  }));
  if (!shown.some((item) => item.focus) && shown[0]) shown[0].focus = true;

  const sourceTitle = messages.find((message) => message.changed && message.sources[0])?.sources[0]?.title
    ?? messages.find((message) => message.sources[0])?.sources[0]?.title
    ?? "";
  const proposal = proposals[0] ?? null;
  const bits = {
    name: name || line("noName"),
    stage: stage ? stageName(stage.key ?? "", stage.name ?? "") : "",
    source: sourceTitle,
    before: proposal?.before ?? "",
    after: proposal?.after ?? "",
  };

  return {
    position: `${index + 1} of ${STEP_IDS.length}`,
    title: line(step.id === "restart" ? "restartStep" : step.id),
    screen,
    change: changeCopy(step.id, bits),
    fiction: line("fiction"),
    recorded: line("recorded"),
    empty: line("empty"),
    excerpt: line("excerpt"),
    source: line("source"),
    sourcesLabel: line("sources"),
    simulatorLabel: line("simulator"),
    pendingLabel: line("pending"),
    approvedLabel: line("approved"),
    waitingLabel: line("waiting"),
    openLabel: line("openFilter"),
    nav: ["board", "conversation", "approvals"].map((id) => ({
      id,
      label: line(id),
      current: (id === "approvals" ? "approval" : id) === screen,
    })),
    controls: {
      prev: { label: line("prev"), disabled: index === 0 },
      next: { label: line("next"), disabled: index === STEP_IDS.length - 1 },
      restart: { label: line("restart"), disabled: false },
    },
    card: deal ? {
      name: name || line("noName"),
      initials: initials(name),
      phone: deal.contact?.phone ?? "",
      title: deal.title ?? "",
      money: formatMoney(deal.value_cents, deal.currency),
      stage: stageName(stage?.key ?? "", stage?.name ?? ""),
    } : null,
    stages: shown,
    messages,
    proposals,
    simulator: screen === "conversation" && deal ? {
      name: name || line("noName"),
      phone: deal.contact?.phone ?? "",
      taps: messages.filter((message) => message.kind === "customer").map((message) => message.body),
    } : null,
  };
}
