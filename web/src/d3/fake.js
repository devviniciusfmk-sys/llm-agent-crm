// In-memory fake of the D3 operations, shaped like contracts/openapi.yaml. DEMO data only.
import { ApiError, getDemoApi } from "../demo/api.js";
import { createLocalApi } from "../demo/engine.js";

export { getDemoApi };

const AT = "2026-12-29T12:00:00Z";
const STAGES = [
  [1, "new", "New", "open"], [2, "qualifying", "Qualifying", "open"], [3, "proposal", "Proposal", "open"],
  [4, "negotiation", "Negotiation", "open"], [5, "won", "Won", "won"], [6, "lost", "Lost", "lost"],
];
const USERS = [{ id: 1, name: "Ana Lima", role: "manager" }, { id: 2, name: "Beto Rocha", role: "seller" }];

export function createFakeApi({ delay = 0, signedIn = true, shared = false } = {}) {
  if (shared || import.meta.env?.VITE_FAKE_API === "1") return getDemoApi();
  // Isolated scenario used by callers that exercise a value change and a stage change.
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
  Object.assign(state, { users: USERS, conversations: [],
    stages: STAGES.map(([id, key, name, kind]) => ({ id, key, name, kind })) });
  state.deals.forEach((d, index) => { d.position = index; d.archived = false; });
  const local = createLocalApi(state, { now: Date.now, signedIn, loginDomain: "soldopampa.demo" });
  const api = { state, calls: [], failNext: null,
    emit() { watchers.forEach((notify) => notify()); },
    subscribe(notify) { watchers.add(notify); return () => watchers.delete(notify); },
    signOut() { return local.logout(); },
  };
  for (const [name, operation] of Object.entries(local)) {
    if (name === "subscribe") continue;
    api[name] = async (...args) => {
      api.calls.push(name);
      await wait();
      if (api.failNext === name) { api.failNext = null; throw new ApiError(500, "error"); }
      return operation(...args);
    };
  }
  return api;
}
