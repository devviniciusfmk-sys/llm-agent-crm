import { getDemoApi } from "../demo/api.js";
import { createLocalApi } from "../demo/engine.js";

export { ApiError } from "../demo/api.js";
export { getDemoApi };

const HOUR = 3600 * 1000;

export function createFakeApi({ now = () => Date.now(), simulator = true, shared = false } = {}) {
  if (shared || import.meta.env?.VITE_FAKE_API === "1") return getDemoApi();
  // Isolated messaging scenario retains the open, closed and opted-out cases.
  const iso = (t) => new Date(t).toISOString();

  const contacts = {
    1: { id: 1, name: 'Marina Souza (demo)', phone: '5551990000001', opted_out: false },
    2: { id: 2, name: 'Carlos Lima (demo)', phone: '5551990000002', opted_out: false },
    3: { id: 3, name: 'Paula Reis (demo)', phone: '5551990000003', opted_out: true },
  };
  const conversations = {
    1: { id: 1, contact: contacts[1], mode: 'agent', assignee_id: null, window_open_until: iso(now() + 20 * HOUR) },
    2: { id: 2, contact: contacts[2], mode: 'human', assignee_id: 2, window_open_until: iso(now() - HOUR) },
    3: { id: 3, contact: contacts[3], mode: 'agent', assignee_id: null, window_open_until: iso(now() + 2 * HOUR) },
  };
  const messages = {
    1: [
      { id: 1, direction: 'in', author: 'customer', body: 'Oi, a garantia do painel cobre quantos anos?', status: 'received', sources: [], created_at: iso(now() - 5 * 60000) },
      { id: 2, direction: 'out', author: 'agent', body: 'A garantia do painel é de 12 anos contra defeito de fabricação (DEMO).', status: 'delivered', sources: [{ chunk_id: 7, document_title: 'Garantia Sol do Pampa', quote: 'Painéis: 12 anos contra defeito de fabricação' }], created_at: iso(now() - 4 * 60000) },
    ],
    2: [
      { id: 3, direction: 'in', author: 'customer', body: 'Quero falar com um atendente', status: 'received', sources: [], created_at: iso(now() - 4 * HOUR) },
    ],
    3: [
      { id: 4, direction: 'in', author: 'customer', body: 'Pare de me enviar mensagens', status: 'received', sources: [], created_at: iso(now() - HOUR) },
    ],
  };

  const state = {
    users: [{ id: 2, name: "Ana Lima", role: "manager" }], stages: [], deals: [], events: [], tasks: [], proposals: [],
    conversations: Object.values(conversations).map((c) => ({ ...c, messages: messages[c.id] })),
  };
  const local = createLocalApi(state, { now, language: "pt", simulator });
  return Object.fromEntries(["listConversations", "listMessages", "sendMessage", "setMode", "simulateMessage"]
    .map((name) => [name, local[name]]));
}
