// Pure logic for the conversations screen (block D2). No DOM, no network.
// Shapes follow contracts/openapi.yaml: Conversation, Message, Error.

export const MODES = Object.freeze({ AGENT: 'agent', HUMAN: 'human' });

const MS_HOUR = 3600 * 1000;

/** What to call a contact: the name, else the phone, else "Unnamed contact". */
export function contactName(contact) {
  return contact.name?.trim() || contact.phone || 'Unnamed contact';
}

/** Display US and Brazilian numbers while preserving other phone formats. */
export function formatPhone(phone) {
  const raw = String(phone ?? '').trim();
  const digits = raw.replace(/\D/g, '');
  if (/^1\d{10}$/.test(digits) && /^[+()\d\s-]+$/.test(raw)) {
    return `+1 ${digits.slice(1, 4)} ${digits.slice(4, 7)}-${digits.slice(7)}`;
  }
  if (digits.startsWith('55') && (digits.length === 12 || digits.length === 13)) {
    const area = digits.slice(2, 4);
    const rest = digits.slice(4);
    const split = rest.length === 9 ? 5 : 4;
    return `+55 ${area} ${rest.slice(0, split)}-${rest.slice(split)}`;
  }
  return raw;
}

/** Compact form for POST /simulator/messages. Presentation spaces are not part of the number. */
export function phoneForApi(phone) {
  const raw = String(phone ?? '').trim();
  const digits = raw.replace(/\D/g, '');
  if (/^1\d{10}$/.test(digits) && /^[+()\d\s-]+$/.test(raw)) return `+${digits}`;
  if (digits.startsWith('55') && (digits.length === 12 || digits.length === 13)) return `+${digits}`;
  return raw;
}

/** True when both values are the same phone after the visual spacing is removed. */
export function samePhone(a, b) {
  const left = phoneForApi(a).replace(/^\+/, '');
  const right = phoneForApi(b).replace(/^\+/, '');
  return left.length > 0 && left === right;
}

/** Window state of a conversation: 'open' | 'closed', plus time left. */
export function windowState(conversation, now = Date.now()) {
  const until = conversation.window_open_until
    ? Date.parse(conversation.window_open_until)
    : NaN;
  if (Number.isNaN(until) || until <= now) {
    return { open: false, remainingMs: 0 };
  }
  return { open: true, remainingMs: until - now };
}

export function formatRemaining(ms) {
  if (ms <= 0) return '0 min';
  const hours = Math.floor(ms / MS_HOUR);
  const minutes = Math.floor((ms % MS_HOUR) / 60000);
  return hours > 0 ? `${hours} h ${minutes} min` : `${minutes} min`;
}

/**
 * Why the reply box is blocked, or null when sending is allowed.
 * Mirrors the 409 cases of POST /api/conversations/{id}/messages.
 * Priority: opt-out, agent mode, closed window.
 */
export function sendBlock(conversation, now = Date.now()) {
  if (conversation.contact.opted_out) {
    return { code: 'opted_out', text: 'This contact asked to stop. Sending is not possible.' };
  }
  if (conversation.mode !== MODES.HUMAN) {
    return { code: 'agent_mode', text: 'The agent is replying. Take over the conversation to write.' };
  }
  if (!windowState(conversation, now).open) {
    return { code: 'window_closed', text: 'The 24 h window closed. Only the customer can reopen the conversation.' };
  }
  return null;
}

export function canSend(conversation, body, now = Date.now()) {
  const text = (body ?? '').trim();
  return text.length > 0 && text.length <= 4096 && sendBlock(conversation, now) === null;
}

/** Action label for the take over / give back button. */
export function modeAction(conversation) {
  return conversation.mode === MODES.HUMAN
    ? { next: MODES.AGENT, label: 'Return to the agent' }
    : { next: MODES.HUMAN, label: 'Take over conversation' };
}

/** Last message first, ties broken by id (desc). Conversations without message go last. */
export function sortConversations(list) {
  const key = (c) => (c.last_message ? Date.parse(c.last_message.created_at) : -Infinity);
  return [...list].sort((a, b) => key(b) - key(a) || b.id - a.id);
}

/** Filter by name/phone text and optional mode. */
export function filterConversations(list, { text = '', mode = null } = {}) {
  const q = text.trim().toLowerCase();
  return list.filter((c) => {
    if (mode && c.mode !== mode) return false;
    if (!q) return true;
    return (
      contactName(c.contact).toLowerCase().includes(q) ||
      (c.contact.phone ?? '').includes(q.replace(/^\+/, ''))
    );
  });
}

/** Short preview for the list. `label` replaces only the author prefix. */
export function preview(conversation, max = 60, label = authorLabel) {
  const m = conversation.last_message;
  if (!m) return 'No messages';
  const prefix = m.direction === 'out' ? `${label(m)}: ` : '';
  const body = m.body.replace(/\s+/g, ' ').trim();
  const text = prefix + body;
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

/** Merge pages of messages, oldest first, without duplicates (by id). */
export function mergeMessages(current, incoming) {
  const byId = new Map();
  for (const m of [...current, ...incoming]) byId.set(m.id, m);
  return [...byId.values()].sort((a, b) => a.id - b.id);
}

/** `before` cursor for the next older page, or null when the page was not full. */
export function olderCursor(messages, pageSize = 50) {
  return messages.length >= pageSize ? messages[0].id : null;
}

/** Human readable author. */
export function authorLabel(message) {
  if (message.author === 'customer') return 'Customer';
  if (message.author === 'agent') return 'Agent';
  return 'Teammate';
}

export const STATUS_LABELS = Object.freeze({
  queued: 'Queued',
  sent: 'Sent',
  delivered: 'Delivered',
  read: 'Read',
  failed: 'Failed',
  received: 'Received',
});

export function statusLabel(message) {
  return STATUS_LABELS[message.status] ?? message.status;
}

/** Map an API Error body (or thrown error) to text for the person. */
export function errorText(code) {
  switch (code) {
    case 'window_closed':
      return 'The 24 h window closed.';
    case 'opted_out':
      return 'The contact asked to stop.';
    case 'agent_mode':
      return 'The conversation is with the agent. Take over before writing.';
    default:
      return 'Could not finish. Try again.';
  }
}

/** Apply a Conversation returned by PUT /mode (or a live event) to the list. */
export function upsertConversation(list, conversation) {
  const i = list.findIndex((c) => c.id === conversation.id);
  if (i === -1) return [conversation, ...list];
  const copy = [...list];
  copy[i] = conversation;
  return copy;
}

/** Pending approval tied to this conversation. Stage names stay on the board rows. */
export function pendingNotice(conversationId, proposals, stages) {
  if (conversationId == null || !Array.isArray(proposals)) return null;
  const mine = proposals.filter((item) =>
    item && item.deal && item.deal.conversation_id === conversationId
    && (item.status == null || item.status === 'pending'));
  if (!mine.length) return null;
  const byId = new Map((Array.isArray(stages) ? stages : []).map((stage) => [stage.id, stage]));
  const move = mine.find((item) =>
    item.action === 'move_stage'
    && item.before && Object.prototype.hasOwnProperty.call(item.before, 'stage_id')
    && item.after && Object.prototype.hasOwnProperty.call(item.after, 'stage_id'));
  const from = move ? byId.get(move.before.stage_id) : null;
  const to = move ? byId.get(move.after.stage_id) : null;
  return {
    count: mine.length,
    fromKey: from?.key || '',
    fromName: from?.name || '',
    toKey: to?.key || '',
    toName: to?.name || '',
    href: '/agent',
  };
}
