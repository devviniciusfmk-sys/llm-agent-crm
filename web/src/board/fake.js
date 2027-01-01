// In-memory fake of the board API, shaped like contracts/openapi.yaml. DEMO data only.
import { ApiError, getDemoApi } from "../demo/api.js";
import { createLocalApi } from "../demo/engine.js";

export { getDemoApi };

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

// The app uses the shared page session. Outside demo mode the historical factory
// remains an isolated board fixture, with its failure and latency controls.
export function createFakeApi(options = {}) {
  if (options.shared || import.meta.env?.VITE_FAKE_API === "1") return getDemoApi();
  const { board = makeBoard(), delay = 0 } = options;
  const state = structuredClone(board);
  const deals = state.stages.flatMap((s) => s.deals.map((d, i) =>
    Object.assign(d, { position: i, archived: false })));
  const local = createLocalApi({ users: state.users, stages: state.stages.map(({ deals, total_cents, ...s }) => s),
    deals, tasks: [], events: [], proposals: [], conversations: [] }, { now: Date.now, language: "en" });
  const listeners = new Set();
  const api = {
    state, calls: [], loads: 0, failNext: null,
    emit() { listeners.forEach((notify) => notify()); },
    subscribe(notify) { listeners.add(notify); return () => listeners.delete(notify); },
    async board() {
      api.loads++;
      await enter("board");
      return local.board();
    },
    async moveDeal(id, body) {
      api.calls.push({ id, body });
      await enter("move");
      const deal = await local.moveDeal(id, body);
      for (const stage of state.stages) {
        stage.deals = deals.filter((d) => d.stage_id === stage.id).sort((a, b) => a.position - b.position);
        stage.total_cents = stage.deals.reduce((sum, d) => sum + d.value_cents, 0);
      }
      return deal;
    },
  };
  async function enter(method) {
    await new Promise((resolve) => setTimeout(resolve, delay));
    if (api.failNext === method) { api.failNext = null; throw new ApiError(500, "error"); }
  }
  return api;
}
