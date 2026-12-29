// In-memory fake of the board API, shaped like contracts/openapi.yaml. DEMO data only.
import { ApiError } from "./api.js";

const NOW = "2026-12-29T12:00:00Z";
const STAGES = [
  ["new", "New", "open"], ["qualifying", "Qualifying", "open"], ["proposal", "Proposal", "open"],
  ["negotiation", "Negotiation", "open"], ["won", "Won", "won"], ["lost", "Lost", "lost"],
];
const NAMES = ["Marina Souza", "João Pereira", "Lúcia Farias", "Carlos Nunes", "Rita Lopes", "Paulo Dias", "Bruna Reis", "Nelson Prates"];
const TITLES = ["Kit residencial 4 kWp", "Telhado comercial", "Sistema rural", "Ampliação de placas"];

export function makeBoard(perStage = [3, 3, 2, 2, 1, 1]) {
  let id = 1;
  const stages = STAGES.map(([key, name, kind], si) => ({
    id: si + 1, key, name, kind, total_cents: 0,
    deals: Array.from({ length: perStage[si] }, () => {
      const n = id++;
      return {
        id: n, title: TITLES[n % TITLES.length], value_cents: 1500000 * (1 + (n % 5)), currency: "BRL",
        stage_id: si + 1, version: 1, stage_entered_at: NOW,
        contact: { id: n, name: NAMES[n % NAMES.length], phone: null, opted_out: false },
        owner_id: n % 3 === 0 ? null : 1 + (n % 2), conversation_id: n, pending_proposals: n % 4 === 0 ? 1 : 0,
        next_task_due_at: null,
      };
    }),
  }));
  stages.forEach((s) => { s.total_cents = s.deals.reduce((a, d) => a + d.value_cents, 0); });
  return { stages, users: [{ id: 1, name: "Ana Lima", role: "manager" }, { id: 2, name: "Beto Rocha", role: "seller" }] };
}

export function createFakeApi({ board = makeBoard(), delay = 0 } = {}) {
  const state = structuredClone(board);
  const wait = () => new Promise((r) => setTimeout(r, delay));
  const watchers = new Set();
  const api = {
    calls: [],
    loads: 0,
    state,
    /** "board" or "move": the next such call fails with 500. */
    failNext: null,
    emit() { watchers.forEach((f) => f()); },
    subscribe(f) { watchers.add(f); return () => watchers.delete(f); },
    async board() {
      api.loads++;
      await wait();
      if (api.failNext === "board") { api.failNext = null; throw new ApiError(500, "error"); }
      return structuredClone(state);
    },
    async moveDeal(id, body) {
      api.calls.push({ id, body });
      await wait();
      if (api.failNext === "move") { api.failNext = null; throw new ApiError(500, "error"); }
      let from, deal;
      for (const s of state.stages) { const d = s.deals.find((x) => x.id === id); if (d) { from = s; deal = d; } }
      if (!deal) throw new ApiError(404, "not_found");
      if (body.version !== deal.version) throw new ApiError(409, "stale_version", "stale", structuredClone(deal));
      const to = state.stages.find((s) => s.id === body.stage_id);
      from.deals = from.deals.filter((d) => d.id !== id);
      let at = to.deals.length;
      if (body.below_id != null) at = to.deals.findIndex((d) => d.id === body.below_id);
      else if (body.above_id != null) at = to.deals.findIndex((d) => d.id === body.above_id) + 1;
      if (from !== to) deal.stage_entered_at = new Date().toISOString();
      deal.stage_id = to.id;
      deal.version += 1;
      to.deals.splice(at, 0, deal);
      for (const s of [from, to]) s.total_cents = s.deals.reduce((a, d) => a + d.value_cents, 0);
      return structuredClone(deal);
    },
  };
  return api;
}
