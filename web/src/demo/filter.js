import { DEMO_NOW } from "./seed.js";

// Project a board response for either the column view or the list view.
const searchable = (value) => String(value ?? "").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

export function filterBoard(board, { query = "", ownerId, attention = false } = {}, conversations = [], now = DEMO_NOW) {
  const text = searchable(query).trim();
  const byId = new Map(conversations.map((c) => [c.id, c]));
  return {
    users: board.users,
    stages: board.stages.map((stage) => {
      const deals = stage.deals.filter((d) => {
        if (ownerId !== undefined && d.owner_id !== ownerId) return false;
        if (text && ![d.contact.name, d.contact.phone, d.title].some((s) => searchable(s).includes(text))) return false;
        if (!attention) return true;
        const chat = byId.get(d.conversation_id);
        const remaining = Date.parse(chat?.window_open_until) - now;
        return d.pending_proposals > 0 || Date.parse(d.next_task_due_at) < now
          || (chat?.last_message?.direction === "in" && remaining > 0 && remaining <= 3600000);
      });
      return { ...stage, deals, total_cents: deals.reduce((sum, d) => sum + d.value_cents, 0) };
    }),
  };
}
