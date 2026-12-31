// In-memory fake of the conversation endpoints of contracts/openapi.yaml.
// Used until block C is merged. Same error codes as the contract. Fictional data (Sol do Pampa, DEMO).

export class ApiError extends Error {
  constructor(status, code, message = code) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

const HOUR = 3600 * 1000;

export function createFakeApi({ now = () => Date.now(), simulator = true } = {}) {
  let nextConv = 4;
  let nextMsg = 100;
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

  const lastOf = (id) => messages[id].at(-1) ?? null;
  const view = (id) => ({ ...conversations[id], last_message: lastOf(id) });
  const get = (id) => {
    if (!conversations[id]) throw new ApiError(404, 'not_found');
    return conversations[id];
  };
  const push = (id, m) => {
    const msg = { id: nextMsg++, sources: [], created_at: iso(now()), ...m };
    messages[id].push(msg);
    return msg;
  };

  return {
    async listConversations() {
      return Object.keys(conversations)
        .map((id) => view(Number(id)))
        .sort((a, b) => Date.parse(b.last_message?.created_at ?? 0) - Date.parse(a.last_message?.created_at ?? 0));
    },
    async listMessages(id, { before } = {}) {
      get(id);
      const all = messages[id].filter((m) => before == null || m.id < before);
      return all.slice(-50);
    },
    async sendMessage(id, { body }) {
      const c = get(id);
      if (c.contact.opted_out) throw new ApiError(409, 'opted_out');
      if (c.mode !== 'human') throw new ApiError(409, 'agent_mode');
      if (Date.parse(c.window_open_until) <= now()) throw new ApiError(409, 'window_closed');
      return push(id, { direction: 'out', author: 'user', body, status: 'queued' });
    },
    async setMode(id, { mode }) {
      const c = get(id);
      c.mode = mode;
      c.assignee_id = mode === 'human' ? 2 : null;
      return view(id);
    },
    // POST /simulator/messages (only when SIMULATOR=1)
    async simulateMessage({ phone, wa_user_id, name, body }) {
      if (!simulator) throw new ApiError(404, 'not_found');
      if (!body || (!phone && !wa_user_id)) throw new ApiError(422, 'invalid');
      const norm = phone ? String(phone).replace(/^\+/, '') : null;
      let c = Object.values(conversations).find((x) => x.contact.phone === norm);
      if (!c) {
        const id = nextConv++;
        const contact = { id: id + 10, name: name ?? norm ?? wa_user_id, phone: norm, opted_out: false };
        c = conversations[id] = { id, contact, mode: 'agent', assignee_id: null, window_open_until: null };
        messages[id] = [];
      }
      c.window_open_until = iso(now() + 24 * HOUR);
      push(c.id, { direction: 'in', author: 'customer', body, status: 'received' });
      if (c.mode === 'agent' && !c.contact.opted_out) {
        push(c.id, { direction: 'out', author: 'agent', body: 'Recebi sua mensagem (resposta de demonstração).', status: 'sent' });
      }
      return { accepted: true, conversation_id: c.id };
    },
  };
}
