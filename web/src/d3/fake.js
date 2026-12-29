// In-memory fake of the D3 operations, shaped like contracts/openapi.yaml. DEMO data only.
import { ApiError } from "./api.js";

const AT = "2026-12-29T12:00:00Z";
const STAGES = [
  [1, "new", "New", "open"], [2, "qualifying", "Qualifying", "open"], [3, "proposal", "Proposal", "open"],
  [4, "negotiation", "Negotiation", "open"], [5, "won", "Won", "won"], [6, "lost", "Lost", "lost"],
];
const USERS = [{ id: 1, name: "Ana Lima", role: "manager" }, { id: 2, name: "Beto Rocha", role: "seller" }];
const FIELD = { move_stage: "stage_id", set_value: "value_cents", set_owner: "owner_id" };

export function createFakeApi({ delay = 0, signedIn = true } = {}) {
  const wait = () => new Promise((r) => setTimeout(r, delay));
  const watchers = new Set();
  const deal = (id, name, title, value, stage, owner, extra = {}) => ({
    id, title, value_cents: value, currency: "BRL", stage_id: stage, version: 1, stage_entered_at: AT,
    contact: { id, name, phone: `+55 51 90000-000${id}`, opted_out: false }, owner_id: owner,
    conversation_id: id, pending_proposals: 0, next_task_due_at: null, ...extra,
  });
  const state = {
    deals: [
      deal(1, "Marina Souza", "Kit residencial 4 kWp", 1800000, 2, 2),
      deal(2, "João Pereira", "Telhado comercial", 5200000, 3, 1),
    ],
    events: [
      { id: 1, deal_id: 1, actor: "agent", user_name: null, action: "created", before: null, after: { title: "Kit residencial 4 kWp", value_cents: 1800000, stage_id: 1, owner_id: 2 }, proposal_id: null, undoes_event_id: null, created_at: AT },
      { id: 2, deal_id: 1, actor: "user", user_name: "Beto Rocha", action: "move_stage", before: { stage_id: 1 }, after: { stage_id: 2 }, proposal_id: null, undoes_event_id: null, created_at: AT },
      { id: 3, deal_id: 2, actor: "agent", user_name: null, action: "created", before: null, after: { title: "Telhado comercial", value_cents: 5200000, stage_id: 3, owner_id: 1 }, proposal_id: null, undoes_event_id: null, created_at: AT },
    ],
    tasks: [{ id: 1, deal_id: 1, title: "Ligar para confirmar a visita", due_at: "2027-01-04T13:00:00Z", done_at: null, created_by: "agent" }],
    proposals: [
      { id: 1, deal_id: 1, action: "move_stage", before: { stage_id: 2 }, after: { stage_id: 3 }, status: "pending", created_at: AT, evidence: { message_id: 10, quote: "pode mandar a proposta", body: "Gostei, pode mandar a proposta por favor." } },
      { id: 2, deal_id: 2, action: "set_value", before: { value_cents: 5200000 }, after: { value_cents: 6100000 }, status: "pending", created_at: AT, evidence: { message_id: 11, quote: "incluir o galpão", body: "Quero incluir o galpão no orçamento." } },
    ],
  };
  let user = signedIn ? USERS[0] : null;

  const api = {
    state,
    calls: [],
    /** Method name: the next such call fails with 500. */
    failNext: null,
    emit() { watchers.forEach((f) => f()); },
    subscribe(f) { watchers.add(f); return () => watchers.delete(f); },
    signOut() { user = null; },
    async session() { await enter("session"); return { user, csrf_token: "demo" }; },
    async login(email, password) {
      await enter("login", false);
      const found = USERS.find((u) => u.name.split(" ")[0].toLowerCase() + "@soldopampa.demo" === email.trim().toLowerCase());
      if (!found || !password) throw new ApiError(401, "bad_credentials");
      user = found;
      return { user, csrf_token: "demo" };
    },
    async logout() { await enter("logout"); user = null; },
    async board() {
      await enter("board");
      return structuredClone({
        users: USERS,
        stages: STAGES.map(([id, key, name, kind]) => {
          const deals = state.deals.filter((d) => d.stage_id === id && !d.archived).map(view);
          return { id, key, name, kind, deals, total_cents: deals.reduce((a, d) => a + d.value_cents, 0) };
        }),
      });
    },
    async dealDetail(id) {
      await enter("dealDetail");
      const d = find(id);
      const events = state.events.filter((e) => e.deal_id === id);
      const last = events.at(-1)?.id;
      return structuredClone({
        deal: view(d),
        events: events.map((e) => ({ ...e, can_undo: e.id === last && e.action !== "archived" })),
        tasks: state.tasks.filter((t) => t.deal_id === id),
      });
    },
    async listProposals(status = "pending") {
      await enter("listProposals");
      return structuredClone(state.proposals.filter((p) => p.status === status)
        .map(({ deal_id, ...p }) => ({ ...p, deal: view(find(deal_id)) })).reverse());
    },
    async approve(id) {
      await enter("approve");
      const p = proposal(id);
      const d = find(p.deal_id);
      if (p.status === "approved") return structuredClone(view(d));
      if (p.status !== "pending") throw new ApiError(409, p.status === "expired" ? "expired" : "already_decided");
      const field = FIELD[p.action];
      if (d[field] !== p.before[field]) { p.status = "expired"; throw new ApiError(409, "expired"); }
      p.status = "approved";
      change(d, p.action, p.before, p.after, { proposal_id: p.id });
      return structuredClone(view(d));
    },
    async reject(id) {
      await enter("reject");
      const p = proposal(id);
      if (p.status !== "pending") throw new ApiError(409, "already_decided");
      p.status = "rejected";
      return null;
    },
    async undo(eventId) {
      await enter("undo");
      const event = state.events.find((e) => e.id === eventId);
      if (!event) throw new ApiError(404, "not_found");
      if (state.events.filter((e) => e.deal_id === event.deal_id).at(-1) !== event) throw new ApiError(409, "not_last_event");
      const d = find(event.deal_id);
      if (event.action === "created") {
        d.archived = true;
        change(d, "archived", { archived: false }, { archived: true }, { undoes_event_id: eventId });
        return null;
      }
      change(d, event.action, event.after, event.before, { undoes_event_id: eventId });
      return structuredClone(view(d));
    },
    async createTask(dealId, { title, due_at }) {
      await enter("createTask");
      find(dealId);
      const task = { id: state.tasks.length + 1, deal_id: dealId, title, due_at, done_at: null, created_by: "user" };
      state.tasks.push(task);
      return structuredClone(task);
    },
    async finishTask(id) {
      await enter("finishTask");
      const task = state.tasks.find((t) => t.id === id);
      if (!task) throw new ApiError(404, "not_found");
      task.done_at ??= new Date().toISOString();
      return structuredClone(task);
    },
    async metrics() {
      await enter("metrics");
      return {
        conversion_by_stage: { new: 0.25, qualifying: 0.4, proposal: 0.55, negotiation: 0.7 },
        idle_days_by_stage: { new: 0.5, qualifying: 2, proposal: 4.3, negotiation: 1 },
        median_first_reply_seconds: 42, proposals_accepted_rate: null, outbound_service_messages_month: 128,
      };
    },
  };

  async function enter(name, needsUser = true) {
    api.calls.push(name);
    await wait();
    if (api.failNext === name) { api.failNext = null; throw new ApiError(500, "error"); }
    if (needsUser && !user) throw new ApiError(401, "unauthenticated");
  }
  function find(id) {
    const d = state.deals.find((x) => x.id === id);
    if (!d || d.archived) throw new ApiError(404, "not_found");
    return d;
  }
  function proposal(id) {
    const p = state.proposals.find((x) => x.id === id);
    if (!p) throw new ApiError(404, "not_found");
    return p;
  }
  function view({ archived, ...d }) {
    return { ...d, pending_proposals: state.proposals.filter((p) => p.deal_id === d.id && p.status === "pending").length };
  }
  function change(d, action, before, after, extra) {
    if (action !== "archived") Object.assign(d, after);
    d.version++;
    state.events.push({
      id: state.events.length + 1, deal_id: d.id, actor: "user", user_name: user.name, action, before, after,
      proposal_id: null, undoes_event_id: null, created_at: new Date().toISOString(), ...extra,
    });
  }
  return api;
}
