import { createApi, ApiError } from "./api.js";
import { createHttpApi } from "../conversations/httpApi.js";
import { getDemoApi, DEMO_NOW } from "../demo/api.js";
import { duration, lookup, queueChange } from "./logic.js";
import { money } from "../lib/display-format.js";

export function homeClock(demo) {
  return demo ? DEMO_NOW : Date.now();
}

export function homeApi(demo) {
  if (demo) return getDemoApi();
  const account = createApi();
  const conversations = createHttpApi();
  return {
    ...account,
    ...conversations,
    async createDeal(body) {
      const { csrf_token } = await account.session();
      const response = await fetch("/api/deals", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf_token },
        body: JSON.stringify(body),
      });
      if (!response.ok) throw new ApiError(response.status, "create_failed");
      return response.json();
    },
  };
}

// Preserve the currency of every visible deal, including on a mixed-currency board.
export function dealValue(deals) {
  const sums = new Map();
  for (const { currency, value_cents } of deals) {
    sums.set(currency, (sums.get(currency) ?? 0) + value_cents);
  }
  return sums.size ? [...sums].map(([currency, cents]) => money(cents, currency)).join(" + ") : money(0);
}

const person = (contact) => contact.name.trim() || contact.phone || "Unnamed contact";
const recentFirst = (left, right) => Date.parse(right.at) - Date.parse(left.at);
const feedSize = 5;

// A deal can leave the caller's view between the board read and this follow-up.
async function ifVisible(read) {
  try {
    return await read();
  } catch (err) {
    if (err?.status === 404) return null;
    throw err;
  }
}

async function recentActivity(api, chats, suggestions, names) {
  const rows = suggestions.map((p) => ({
    key: `proposal-${p.id}`, name: person(p.deal.contact), at: p.created_at, kind: "suggestion",
    text: p.action === "move_stage" ? `Suggested a move to ${names.stage(p.after.stage_id)}`
      : `Suggested a change: ${queueChange(p.before, p.after, names, p.deal.currency)}`,
    href: `/aprovacoes?id=${p.id}&status=${p.status}`,
  })).sort(recentFirst).slice(0, feedSize);

  // Conversations arrive newest first. Once a conversation predates row five,
  // neither it nor a later page can change the five most recent entries.
  for (const chat of chats) {
    if (!chat.last_message) continue;
    const tooOld = (at) => rows.length >= feedSize && Date.parse(at) < Date.parse(rows[feedSize - 1].at);
    if (tooOld(chat.last_message.created_at)) break;
    let before;
    for (;;) {
      const messages = await ifVisible(() => api.listMessages(chat.id, before ? { before } : {}));
      if (!messages) break;
      for (const m of messages.filter((message) => message.author === "agent")) {
        rows.push({ key: `message-${m.id}`, at: m.created_at, name: person(chat.contact),
          kind: "reply", text: m.body, href: `/conversas?id=${chat.id}` });
      }
      rows.sort(recentFirst).splice(feedSize);
      if (messages.length < 50 || tooOld(messages[0].created_at)) break;
      before = messages[0].id;
    }
  }
  return rows;
}

export async function readHome(api) {
  const [board, metrics, chats, ...queues] = await Promise.all([
    api.board(), api.metrics(), api.listConversations(),
    ...["pending", "approved", "rejected", "expired"].map((status) => api.listProposals(status)),
  ]);
  const names = lookup(board);
  const deals = board.stages.flatMap((s) => s.deals);
  const contacts = new Map([...deals, ...chats].map(({ contact }) => [contact.id, contact]));
  const [taskLists, activity] = await Promise.all([
    Promise.all(deals.filter((d) => d.next_task_due_at).map(async (deal) => {
      const detail = await ifVisible(() => api.dealDetail(deal.id));
      if (!detail) return [];
      return detail.tasks.filter((t) => !t.done_at).map((t) => ({ ...t, name: person(deal.contact) }));
    })),
    recentActivity(api, chats, queues.flat(), names),
  ]);
  const open = board.stages.filter((s) => s.kind === "open");
  const won = board.stages.filter((s) => s.kind === "won").flatMap((s) => s.deals);
  return {
    open, openDeals: open.flatMap((s) => s.deals), won,
    firstReply: duration(metrics.median_first_reply_seconds),
    contacts: [...contacts].map(([id, contact]) => ({ id, name: person(contact) }))
      .sort((a, b) => a.name.localeCompare(b.name)),
    tasks: taskLists.flat().sort((a, b) => Date.parse(a.due_at) - Date.parse(b.due_at)),
    windows: chats.filter((c) => !c.contact.opted_out && c.last_message?.direction === "in" && c.window_open_until)
      .map((c) => ({ id: c.id, name: person(c.contact), until: c.window_open_until }))
      .sort((a, b) => Date.parse(a.until) - Date.parse(b.until)),
    pending: queues[0].map((p) => ({ id: p.id, name: person(p.deal.contact),
      change: queueChange(p.before, p.after, names, p.deal.currency) })),
    activity,
  };
}
