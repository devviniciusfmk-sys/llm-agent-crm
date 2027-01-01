// Board logic: no DOM, no network. The stage age reads the page language. Tested in web/tests.
import { getLanguage } from "../lib/i18n.js";
export function findDeal(stages, dealId) {
  for (const s of stages) {
    const i = s.deals.findIndex((d) => d.id === dealId);
    if (i >= 0) return { stage: s, index: i, deal: s.deals[i] };
  }
  return null;
}

// The client sends neighbours, never a position number (see openapi moveDeal).
// `index` is the insertion slot among the target column's deals WITHOUT the moving one.
export function neighbours(stages, dealId, stageId, index) {
  const target = stages.find((s) => s.id === stageId);
  if (!target) throw new Error(`unknown stage ${stageId}`);
  const rest = target.deals.filter((d) => d.id !== dealId);
  const i = Math.max(0, Math.min(index, rest.length));
  return {
    above_id: i > 0 ? rest[i - 1].id : null,
    below_id: i < rest.length ? rest[i].id : null,
  };
}

const total = (deals) => deals.reduce((n, d) => n + d.value_cents, 0);

export function applyMove(stages, dealId, stageId, index) {
  const found = findDeal(stages, dealId);
  if (!found) return stages;
  const moved = { ...found.deal, stage_id: stageId };
  return stages.map((s) => {
    let deals = s.deals.filter((d) => d.id !== dealId);
    if (s.id === stageId) {
      const i = Math.max(0, Math.min(index, deals.length));
      deals = [...deals.slice(0, i), moved, ...deals.slice(i)];
    }
    return { ...s, deals, total_cents: total(deals) };
  });
}

export function isNoop(stages, dealId, stageId, index) {
  const f = findDeal(stages, dealId);
  return !!f && f.stage.id === stageId && f.index === Math.max(0, Math.min(index, f.stage.deals.length - 1));
}

export function replaceDeal(stages, deal) {
  return stages.map((s) => {
    const deals = s.deals.map((d) => (d.id === deal.id ? deal : d));
    return { ...s, deals, total_cents: total(deals) };
  });
}

// The API sends stage names in English: the screen names them by the stable key.
export function localizeStages(stages, names) {
  return stages.map((s) => ({ ...s, name: names[s.key] ?? s.name }));
}

// What a card shows. The API name is "" when the customer never sent one.
export function cardDeal(deal) {
  const name = deal.contact.name.trim() || deal.contact.phone || "Unnamed contact";
  return { ...deal, contact: { ...deal.contact, name } };
}

export function stageAge(enteredAt, now = Date.now()) {
  const h = Math.floor((now - new Date(enteredAt).getTime()) / 3.6e6);
  if (Number.isNaN(h)) return "";
  const en = getLanguage() === "en";
  if (h < 1) return en ? "in stage for less than 1 h" : "na etapa há menos de 1 h";
  const amount = h < 24 ? h : Math.floor(h / 24);
  const unit = h < 24 ? "h" : "d";
  return en ? `in stage for ${amount} ${unit}` : `na etapa há ${amount} ${unit}`;
}

// Keyboard: Space lifts, arrows move, Space/Enter drop, Escape or Tab cancel.
// Enter on a resting card is left to the card itself (it opens the deal).
export const idle = Object.freeze({ mode: "idle" });

export function keyboard(state, key, stages, dealId) {
  if (state.mode === "idle") {
    if (key !== " ") return { state, action: null };
    const f = findDeal(stages, dealId);
    if (!f) return { state, action: null };
    return {
      state: { mode: "lifted", dealId, stageId: f.stage.id, index: f.index },
      action: null,
      say: `${f.deal.title} lifted. Use the arrow keys to move, Space to drop or Escape to cancel.`,
    };
  }
  const { stageId, index } = state;
  const col = stages.findIndex((s) => s.id === stageId);
  const size = (c) => stages[c].deals.filter((d) => d.id !== state.dealId).length;
  let next = null;
  if (key === "ArrowUp") next = { stageId, index: Math.max(0, index - 1) };
  else if (key === "ArrowDown") next = { stageId, index: Math.min(size(col), index + 1) };
  else if (key === "ArrowLeft" && col > 0) next = { stageId: stages[col - 1].id, index: Math.min(index, size(col - 1)) };
  else if (key === "ArrowRight" && col < stages.length - 1) next = { stageId: stages[col + 1].id, index: Math.min(index, size(col + 1)) };
  if (next) {
    const name = stages.find((s) => s.id === next.stageId).name;
    return { state: { ...state, ...next }, action: null, say: `${name}, position ${next.index + 1}.` };
  }
  if (key === "Escape" || key === "Tab") return { state: idle, action: { type: "cancel" }, say: "Move canceled." };
  if (key === " " || key === "Enter") {
    return { state: idle, action: { type: "drop", dealId: state.dealId, stageId, index }, say: "" };
  }
  return { state, action: null };
}

// Pointer drag: pick the insertion slot from the vertical midpoints of the other cards.
export function slotFromY(midYs, y) {
  let i = 0;
  while (i < midYs.length && y > midYs[i]) i++;
  return i;
}
export function columnFromX(rects, x) {
  let best = 0, dist = Infinity;
  rects.forEach((r, i) => {
    const d = x < r.left ? r.left - x : x > r.right ? x - r.right : 0;
    if (d < dist) { dist = d; best = i; }
  });
  return best;
}

export function explain(err) {
  if (err && err.status === 409) return { refresh: true, text: "Someone else changed this deal. Refreshing the pipeline." };
  if (err && err.status === 401) return { refresh: false, text: "Your session expired. Sign in again." };
  if (err && err.status === 403) return { refresh: false, text: "You do not have permission to move this deal." };
  return { refresh: false, text: "Unable to move this deal. Its previous position was restored." };
}

/** Local view only. "open" is every stage still in play; won and lost are the other two filters. */
export function stagesForFilter(stages, filter) {
  if (filter === "won") return stages.filter((s) => s.kind === "won");
  if (filter === "lost") return stages.filter((s) => s.kind === "lost");
  return stages.filter((s) => s.kind === "open");
}

export function dealsIn(stages) {
  return stages.reduce((n, s) => n + s.deals.length, 0);
}

/** Five cards on a wide board, four on a narrow one, until the reader asks for the rest. */
export function shownDeals(deals, limit, expanded) {
  if (expanded || deals.length <= limit) return { deals, hidden: 0 };
  return { deals: deals.slice(0, limit), hidden: deals.length - limit };
}

export function normalizeSearch(value) {
  return String(value ?? "").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

/** Pending suggestion, overdue task, or a customer reply inside the last hour of the window. */
export function needsAttention(deal, chat, now = Date.now()) {
  const due = Date.parse(deal.next_task_due_at);
  const remaining = Date.parse(chat?.window_open_until) - now;
  return deal.pending_proposals > 0
    || (!Number.isNaN(due) && due < now)
    || (chat?.last_message?.direction === "in" && remaining > 0 && remaining <= 3600000);
}

export function matchDeal(deal, { query = "", ownerId = null, attention = false, chat = null, now = Date.now() } = {}) {
  if (ownerId != null && deal.owner_id !== ownerId) return false;
  const text = normalizeSearch(query).trim();
  if (text) {
    const hay = [deal.contact?.name, deal.contact?.phone, deal.title].map(normalizeSearch);
    if (!hay.some((part) => part.includes(text))) return false;
  }
  if (attention && !needsAttention(deal, chat, now)) return false;
  return true;
}

/** Local view. Totals follow the deals that remain on screen. */
export function filterStages(stages, options = {}, chatsById = new Map()) {
  return stages.map((stage) => {
    const deals = stage.deals.filter((deal) => matchDeal(deal, {
      ...options,
      chat: chatsById.get(deal.conversation_id) ?? null,
    }));
    return { ...stage, deals, total_cents: deals.reduce((sum, deal) => sum + deal.value_cents, 0) };
  });
}
