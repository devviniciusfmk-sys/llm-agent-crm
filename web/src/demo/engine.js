import { ApiError } from "../board/api.js";
import { describeSuggestion, lookup } from "../workspace/logic.js";
import { financing } from "./catalog.js";
import { metricsFor } from "./metrics.js";
import { DAY, iso, makeMessage } from "./seed.js";


const latestFirst = (a, b) => b.created_at.localeCompare(a.created_at) || b.id - a.id;
const nextId = (rows) => rows.reduce((max, row) => Math.max(max, row.id), 0) + 1;
const invalid = () => { throw new ApiError(422, "invalid_request"); };
const missing = () => { throw new ApiError(404, "not_found"); };
const nonEmpty = (value) => typeof value === "string" && value.trim().length > 0;
const validValue = (value) => Number.isSafeInteger(value) && value >= 0;

export function createLocalApi(state, { now, simulator = true, signedIn = true, delay = 0,
  normalizePhone = (digits) => digits, loginDomain = "demo.test" }) {
  const { deals, stages, users, events, tasks, conversations, proposals, sampleActivityDealId } = state;
  const watchers = new Set();
  const receipts = new Map();
  let user = signedIn ? users[0] : null;
  let nextMessage = nextId(conversations.flatMap((c) => c.messages));
  const stamp = () => iso(now());
  const emit = () => watchers.forEach((notify) => notify());
  const session = () => ({ user, csrf_token: "demo", recorded_replies: true });
  const visible = (d) => user?.role === "manager" || d.owner_id == null || d.owner_id === user?.id;
  const liveDeals = () => deals.filter((d) => visible(d) && !d.archived);
  const visibleChat = (c) => user.role === "manager" || c.assignee_id === user.id
    || deals.some((d) => visible(d) && d.contact.id === c.contact.id);
  const dealById = (id) => deals.find((d) => d.id === id && visible(d)) ?? missing();
  const chatById = (id) => conversations.find((c) => c.id === id && visibleChat(c)) ?? missing();
  const inStage = (stageId) => deals.filter((d) => d.stage_id === stageId && !d.archived)
    .sort((a, b) => a.position - b.position || a.id - b.id);
  const lastPosition = (stageId) => (inStage(stageId).at(-1)?.position ?? 0) + 1;
  const tasksFor = (id) => tasks.filter((t) => t.deal_id === id).sort((a, b) => a.due_at.localeCompare(b.due_at) || a.id - b.id);
  function dealView({ archived, position, ...deal }) {
    return { ...deal, pending_proposals: proposals.filter((p) => p.deal_id === deal.id && p.status === "pending").length,
      next_task_due_at: tasksFor(deal.id).find((t) => !t.done_at)?.due_at ?? null };
  }
  function canHandle(c) {
    if (c.assignee_id != null && c.assignee_id !== user.id && user.role !== "manager") {
      throw new ApiError(409, "not_assignee");
    }
  }
  function chatView({ messages, wa_user_id, ...c }) {
    return { ...c, last_message: messages.at(-1) ?? null };
  }
  function sampleActivity(deal) {
    const names = lookup({ stages, users });
    const chat = conversations.find((c) => c.id === deal.conversation_id && visibleChat(c));
    const replies = (chat?.messages ?? []).filter((m) => m.activity_summary).map((m) => ({
      key: `message-${m.id}`, who: m.author === "agent" ? "Agent" : "Sales team",
      title: m.activity_summary, created_at: m.created_at,
    }));
    const suggestions = proposals.filter((p) => p.deal_id === deal.id).map((p) => ({
      key: `proposal-${p.id}`, who: "Agent", title: describeSuggestion(p, names, deal.currency), created_at: p.created_at,
    }));
    return [...replies, ...suggestions];
  }
  function conflict(code, d) { throw new ApiError(409, code, code, structuredClone(dealView(d))); }
  function current(id, version) {
    const d = dealById(id);
    if (d.archived) missing();
    if (!Number.isSafeInteger(version)) invalid();
    if (d.version !== version) conflict("stale_version", d);
    return d;
  }
  function checkOwner(d, target) {
    if (target !== null && !users.some((u) => u.id === target)) invalid();
    if (target !== d.owner_id && user.role !== "manager" && !(d.owner_id === null && target === user.id)) {
      throw new ApiError(403, "forbidden");
    }
  }
  function record(d, action, before, after, extra = {}) {
    events.push({ id: nextId(events), deal_id: d.id, actor: "user", user_name: user.name, action,
      before, after, proposal_id: null, undoes_event_id: null, created_at: stamp(), ...extra });
  }
  function change(d, action, before, after, extra) {
    Object.assign(d, after);
    d.version++;
    record(d, action, before, after, extra);
  }
  function place(d) {
    return { stage_id: d.stage_id, position: d.position, stage_entered_at: d.stage_entered_at };
  }
  function move(d, target, position, extra) {
    if (!stages.some((s) => s.id === target)) invalid();
    const before = place(d);
    const changedStage = target !== d.stage_id;
    change(d, changedStage ? "move_stage" : "reordered", before,
      { stage_id: target, position, stage_entered_at: changedStage ? stamp() : d.stage_entered_at }, extra);
  }
  function archive(d, extra) {
    proposals.filter((p) => p.deal_id === d.id && p.status === "pending").forEach((p) => { p.status = "expired"; });
    change(d, "archived", { archived: false }, { archived: true }, extra);
  }
  function decision(id) {
    const p = proposals.find((row) => row.id === id) ?? missing();
    return [p, dealById(p.deal_id)];
  }
  function requirePending(p, d) {
    if (p.status !== "pending") conflict(p.status === "expired" ? "expired" : "already_decided", d);
  }
  const reversible = (e, d) => !d.archived && e.undoes_event_id == null &&
    ["created", "move_stage", "reordered", "set_value", "set_owner", "edited"].includes(e.action);
  const matchesProposal = (p) => deals.some((d) => d.id === p.deal_id && visible(d));
  const operations = {
    session,
    login(email, password) {
      const normalized = typeof email === "string" ? email.trim().toLowerCase() : "";
      const found = users.find((u) => {
        const name = u.name.split(" ")[0].toLowerCase();
        return normalized === name + "@" + loginDomain;
      });
      if (!found || !nonEmpty(password)) throw new ApiError(401, "bad_credentials");
      user = found;
      return session();
    },
    logout() { user = null; return null; },
    board() {
      return { users, stages: stages.map((s) => {
        const cards = inStage(s.id).filter(visible).map(dealView);
        return { ...s, deals: cards, total_cents: cards.reduce((sum, d) => sum + d.value_cents, 0) };
      }) };
    },
    dealDetail(id) {
      const d = dealById(id);
      const history = events.filter((e) => e.deal_id === id);
      return { deal: dealView(d), tasks: tasksFor(id), events: history.map(({ deal_id, ...e }) =>
        ({ ...e, can_undo: history.at(-1).id === e.id && reversible(e, d) })),
        ...(id === sampleActivityDealId && { activity: sampleActivity(d) }) };
    },
    createDeal({ contact_id, title, value_cents = 0 }) {
      if (!nonEmpty(title) || !validValue(value_cents)) invalid();
      title = title.trim();
      const contact = liveDeals().find((d) => d.contact.id === contact_id)?.contact
        ?? conversations.find((c) => c.contact.id === contact_id && visibleChat(c))?.contact;
      if (!contact) invalid();
      const stage_id = stages.find((s) => s.key === "new").id;
      const deal = { id: nextId(deals), contact, title, value_cents, currency: "USD", stage_id,
        owner_id: user.role === "manager" ? null : user.id, version: 1, stage_entered_at: stamp(),
        conversation_id: conversations.find((c) => c.contact.id === contact_id)?.id ?? null,
        position: lastPosition(stage_id), archived: false };
      deals.push(deal);
      record(deal, "created", null, { title, value_cents, stage_id, owner_id: deal.owner_id });
      return dealView(deal);
    },
    editDeal(id, fields) {
      const body = { ...fields };
      if (body.title == null) delete body.title;
      if (body.value_cents == null) delete body.value_cents;
      if (typeof body.title === "string") body.title = body.title.trim();
      const d = current(id, body.version);
      if ("title" in body && !nonEmpty(body.title) || "value_cents" in body && !validValue(body.value_cents)) invalid();
      if ("owner_id" in body) checkOwner(d, body.owner_id);
      const keys = ["title", "value_cents", "owner_id"].filter((k) => k in body && body[k] !== d[k]);
      if (keys.length) {
        const action = keys.length === 1 && ({ value_cents: "set_value", owner_id: "set_owner" })[keys[0]] || "edited";
        change(d, action, Object.fromEntries(keys.map((k) => [k, d[k]])), Object.fromEntries(keys.map((k) => [k, body[k]])));
      }
      return dealView(d);
    },
    moveDeal(id, { stage_id, version, above_id, below_id }) {
      const d = current(id, version);
      const others = inStage(stage_id).filter((card) => card.id !== id);
      function indexOf(neighbour) {
        const i = others.findIndex((card) => card.id === neighbour && visible(card));
        if (i < 0) conflict("stale_version", d);
        return i;
      }
      const above = above_id == null ? null : indexOf(above_id);
      const below = below_id == null ? null : indexOf(below_id);
      if (above != null && below != null && above >= below) conflict("stale_version", d);
      const slot = above != null ? above + 1 : below ?? others.length;
      const left = others[slot - 1]?.position;
      const right = others[slot]?.position;
      const position = left == null ? (right ?? 1) - 1 : right == null ? left + 1 : (left + right) / 2;
      move(d, stage_id, position);
      return dealView(d);
    },
    archiveDeal(id, { version }) { archive(current(id, version)); return null; },
    listProposals(status = "pending") {
      if (!["pending", "approved", "rejected", "expired"].includes(status)) invalid();
      return proposals.filter((p) => p.status === status && matchesProposal(p)).sort(latestFirst)
        .map(({ deal_id, ...p }) => ({ ...p, deal: dealView(dealById(deal_id)) }));
    },
    approve(id) {
      const [p, d] = decision(id);
      if (p.status === "approved") return dealView(d);
      requirePending(p, d);
      const key = { move_stage: "stage_id", set_value: "value_cents", set_owner: "owner_id" }[p.action];
      if (d.archived || d[key] !== p.before[key]) {
        p.status = "expired";
        emit();
        conflict("expired", d);
      }
      if (key === "owner_id") checkOwner(d, p.after.owner_id);
      if (key === "stage_id") move(d, p.after.stage_id, lastPosition(p.after.stage_id), { proposal_id: id });
      else change(d, p.action, p.before, p.after, { proposal_id: id });
      p.status = "approved";
      return dealView(d);
    },
    reject(id) {
      const [p, d] = decision(id);
      requirePending(p, d);
      p.status = "rejected";
      return null;
    },
    undo(id) {
      const e = events.find((row) => row.id === id) ?? missing();
      const d = dealById(e.deal_id);
      if (events.filter((row) => row.deal_id === d.id).at(-1) !== e) conflict("not_last_event", d);
      if (!reversible(e, d)) conflict("not_undoable", d);
      if (e.action === "created") { archive(d, { undoes_event_id: id }); return dealView(d); }
      const before = { ...e.before };
      if ("owner_id" in before && !(e.user_name === user.name && before.owner_id === null && d.owner_id === user.id)) {
        checkOwner(d, before.owner_id);
      }
      if ("stage_id" in before) {
        before.position ??= lastPosition(before.stage_id);
        before.stage_entered_at ??= stamp();
      }
      change(d, e.action, e.after, before, { undoes_event_id: id });
      return dealView(d);
    },
    createTask(id, { title, due_at }) {
      if (dealById(id).archived) throw new ApiError(409, "archived");
      if (!nonEmpty(title) || [...title].length > 200 || typeof due_at !== "string" ||
        !/(?:Z|[+-]\d{2}:?\d{2})$/i.test(due_at) || !Number.isFinite(Date.parse(due_at))) invalid();
      title = title.trim();
      const task = { id: nextId(tasks), deal_id: id, title, due_at: iso(due_at), done_at: null, created_by: "user" };
      tasks.push(task);
      return task;
    },
    finishTask(id) {
      const task = tasks.find((t) => t.id === id) ?? missing();
      dealById(task.deal_id);
      task.done_at ??= stamp();
      return task;
    },
    listConversations() {
      return conversations.filter(visibleChat).map(chatView).sort((a, b) =>
        (b.last_message?.created_at ?? "").localeCompare(a.last_message?.created_at ?? "")
        || (b.last_message?.id ?? 0) - (a.last_message?.id ?? 0));
    },
    listMessages(id, { before } = {}) {
      return chatById(id).messages.filter((m) => before == null || m.id < before).slice(-50);
    },
    setMode(id, { mode }) {
      const c = chatById(id);
      if (mode !== "human" && mode !== "agent") invalid();
      canHandle(c);
      c.mode = mode;
      c.assignee_id = mode === "human" ? user.id : null;
      return chatView(c);
    },
    sendMessage(id, { body }) {
      const c = chatById(id);
      if (!nonEmpty(body) || [...body].length > 4096) invalid();
      const blocked = c.contact.opted_out ? "opted_out" : c.mode !== "human" ? "agent_mode"
        : !(Date.parse(c.window_open_until) > now()) ? "window_closed" : null;
      if (blocked) throw new ApiError(409, blocked);
      canHandle(c);
      const message = { ...makeMessage(nextMessage++, "user", body, now()), status: "queued" };
      c.messages.push(message);
      queueMicrotask(() => { message.status = "sent"; emit(); });
      return message;
    },
    simulateMessage({ phone, wa_user_id, name, body, provider_message_id }) {
      if (!simulator) missing();
      const digits = phone ? normalizePhone(String(phone).replace(/[^0-9]/g, "")) : "";
      if (!nonEmpty(body) || [...body].length > 4096 || (!digits && !nonEmpty(wa_user_id))) invalid();
      if (phone && !digits) invalid();
      if (provider_message_id && receipts.has(provider_message_id)) {
        const receipt = receipts.get(provider_message_id);
        chatById(receipt.conversation_id);
        return receipt;
      }
      let c = conversations.find((c) => digits && c.contact.phone?.replace(/[^0-9]/g, "") === digits ||
        wa_user_id && c.wa_user_id === wa_user_id);
      if (c && !visibleChat(c)) missing();
      if (!c) {
        const contacts = [...deals, ...conversations].map((row) => row.contact);
        const existing = digits ? contacts.find((contact) => contact.phone?.replace(/[^0-9]/g, "") === digits) : null;
        if (existing && user.role !== "manager" && !liveDeals().some((d) => d.contact.id === existing.id)) missing();
        const contact = existing ?? { id: nextId(contacts), name: name ?? "", phone: digits ? "+" + digits : null, opted_out: false };
        c = { id: nextId(conversations), contact, mode: "agent", assignee_id: null, messages: [], window_open_until: null };
        conversations.push(c);
        deals.filter((d) => d.contact.id === contact.id).forEach((d) => { d.conversation_id = c.id; });
      }
      if (wa_user_id) c.wa_user_id = wa_user_id;
      c.messages.push(makeMessage(nextMessage++, "customer", body, now()));
      c.window_open_until = iso(now() + DAY);
      if (c.mode === "agent" && !c.contact.opted_out) {
        const aboutFinancing = /financ|down payment|monthly payments?|installments/i.test(body);
        const answer = aboutFinancing ? financing.quote : "Thanks. I’ll pass your message to the team.";
        c.messages.push(makeMessage(nextMessage++, "agent", answer, now(), aboutFinancing ? [financing] : []));
      }
      const result = { accepted: true, conversation_id: c.id };
      if (provider_message_id) receipts.set(provider_message_id, result);
      return result;
    },
    metrics() {
      return metricsFor(stages, liveDeals(), events, conversations.filter(visibleChat), proposals.filter(matchesProposal), now());
    },
  };

  const reads = new Set(["session", "board", "dealDetail", "listProposals", "listConversations", "listMessages", "metrics"]);
  const api = Object.fromEntries(Object.entries(operations).map(([method, operation]) => [method, async (...args) => {
    if (delay) await new Promise((resolve) => setTimeout(resolve, delay));
    if (method !== "login" && !user) throw new ApiError(401, "unauthenticated");
    const result = structuredClone(operation(...args));
    if (!reads.has(method)) emit();
    return result;
  }]));
  api.subscribe = (notify) => {
    watchers.add(notify);
    return () => watchers.delete(notify);
  };
  return api;
}
