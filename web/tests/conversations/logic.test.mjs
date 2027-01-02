import test from 'node:test';
import assert from 'node:assert/strict';
import {
  canSend, contactName, filterConversations, formatPhone, formatRemaining, mergeMessages, modeAction, olderCursor,
  pendingNotice, phoneForApi, preview, samePhone, sendBlock, sortConversations, upsertConversation, windowState,
} from '../../src/conversations/logic.js';
import { createFakeApi, ApiError } from '../../src/conversations/fakeApi.js';
import { createHttpApi } from '../../src/conversations/httpApi.js';

const NOW = Date.parse('2026-12-29T12:00:00Z');
const conv = (o = {}) => ({
  id: 1, mode: 'human', assignee_id: 2, last_message: null,
  window_open_until: new Date(NOW + 3600000).toISOString(),
  contact: { id: 1, name: 'Avery', phone: '5551999', opted_out: false }, ...o,
});

test('send allowed only in human mode with open window', () => {
  assert.equal(sendBlock(conv(), NOW), null);
  assert.equal(sendBlock(conv({ mode: 'agent' }), NOW).code, 'agent_mode');
  assert.equal(sendBlock(conv({ window_open_until: new Date(NOW - 1).toISOString() }), NOW).code, 'window_closed');
  assert.equal(sendBlock(conv({ window_open_until: null }), NOW).code, 'window_closed');
});

test('opt-out wins over every other block', () => {
  const c = conv({ mode: 'agent', window_open_until: null, contact: { id: 1, name: 'A', phone: null, opted_out: true } });
  assert.equal(sendBlock(c, NOW).code, 'opted_out');
});

test('canSend rejects empty, blank and too long text', () => {
  assert.equal(canSend(conv(), '  ', NOW), false);
  assert.equal(canSend(conv(), 'x'.repeat(4097), NOW), false);
  assert.equal(canSend(conv(), 'hi', NOW), true);
  assert.equal(canSend(conv({ mode: 'agent' }), 'hi', NOW), false);
});

test('window state and remaining text', () => {
  assert.equal(windowState(conv(), NOW).remainingMs, 3600000);
  assert.equal(formatRemaining(5400000), '1 h 30 min');
  assert.equal(formatRemaining(120000), '2 min');
  assert.equal(formatRemaining(0), '0 min');
});

test('mode action toggles take over and give back', () => {
  assert.deepEqual(modeAction(conv({ mode: 'agent' })), { next: 'human', label: 'Take over conversation' });
  assert.deepEqual(modeAction(conv()), { next: 'agent', label: 'Return to the agent' });
});

test('sort last message first, empty last', () => {
  const m = (t) => ({ id: 1, direction: 'in', author: 'customer', body: 'x', status: 'received', sources: [], created_at: t });
  const out = sortConversations([
    conv({ id: 1, last_message: m('2026-12-29T10:00:00Z') }),
    conv({ id: 2, last_message: null }),
    conv({ id: 3, last_message: m('2026-12-29T11:00:00Z') }),
  ]);
  assert.deepEqual(out.map((c) => c.id), [3, 1, 2]);
});

test('filter by text, phone and mode', () => {
  const list = [conv({ id: 1 }), conv({ id: 2, mode: 'agent', contact: { id: 2, name: 'Ben', phone: '5551888', opted_out: false } })];
  assert.deepEqual(filterConversations(list, { text: 'be' }).map((c) => c.id), [2]);
  assert.deepEqual(filterConversations(list, { text: '+5551999' }).map((c) => c.id), [1]);
  assert.deepEqual(filterConversations(list, { mode: 'agent' }).map((c) => c.id), [2]);
});

test('preview prefixes own messages and truncates', () => {
  const m = { direction: 'out', author: 'user', body: 'a'.repeat(100) };
  const p = preview(conv({ last_message: m }), 20);
  assert.equal(p.length, 20);
  assert.ok(p.startsWith('Teammate: '));
  assert.ok(preview(conv({ last_message: { ...m, author: 'agent' } })).startsWith('Agent: '));
  const body = 'My electric bill is about $450.';
  const en = preview(conv({ last_message: { direction: 'out', author: 'agent', body } }), 60, () => 'Agent');
  assert.equal(en, `Agent: ${body}`);
  assert.equal(preview(conv()), 'No messages');
});

test('merge messages dedupes and orders; cursor only for full pages', () => {
  const a = [{ id: 2 }, { id: 3 }];
  assert.deepEqual(mergeMessages(a, [{ id: 1 }, { id: 3 }]).map((m) => m.id), [1, 2, 3]);
  assert.equal(olderCursor(a, 50), null);
  assert.equal(olderCursor(Array.from({ length: 50 }, (_, i) => ({ id: i + 10 })), 50), 10);
});

test('upsert replaces or prepends', () => {
  assert.equal(upsertConversation([conv()], conv({ mode: 'agent' }))[0].mode, 'agent');
  assert.equal(upsertConversation([conv()], conv({ id: 9 })).length, 2);
});

test('fake API mirrors the contract 409 codes', async () => {
  const api = createFakeApi({ now: () => NOW });
  await assert.rejects(api.sendMessage(1, { body: 'hi' }), (e) => e.status === 409 && e.code === 'agent_mode');
  await assert.rejects(api.sendMessage(2, { body: 'hi' }), (e) => e.code === 'window_closed');
  await assert.rejects(api.sendMessage(3, { body: 'hi' }), (e) => e.code === 'opted_out');
  const c = await api.setMode(1, { mode: 'human' });
  assert.equal(c.mode, 'human');
  const m = await api.sendMessage(1, { body: 'hi' });
  assert.equal(m.status, 'queued');
  assert.equal(m.author, 'user');
  await assert.rejects(api.listMessages(99), ApiError);
});

test('fake simulator creates a conversation and the agent answers only in agent mode', async () => {
  const api = createFakeApi({ now: () => NOW });
  const r = await api.simulateMessage({ phone: '+16085550195', name: 'Taylor', body: 'How much is it?' });
  const msgs = await api.listMessages(r.conversation_id);
  assert.deepEqual(msgs.map((m) => m.author), ['customer', 'agent']);
  await api.setMode(r.conversation_id, { mode: 'human' });
  await api.simulateMessage({ phone: '16085550195', body: 'How long will it take?' });
  assert.equal((await api.listMessages(r.conversation_id)).length, 3);
  const off = createFakeApi({ simulator: false });
  await assert.rejects(off.simulateMessage({ phone: '1', body: 'x' }), (e) => e.status === 404);
});

test('http client sends CSRF on writes only and maps error codes', async () => {
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url, init });
    if (url.endsWith('/mode')) return { ok: false, status: 409, json: async () => ({ code: 'agent_mode', message: 'x' }) };
    return { ok: true, status: 200, json: async () => [] };
  };
  const api = createHttpApi({ csrfToken: () => 'tok', fetchImpl });
  await api.listConversations();
  assert.equal(calls[0].init.headers['X-CSRF-Token'], undefined);
  await assert.rejects(api.setMode(1, { mode: 'human' }), (e) => e.code === 'agent_mode' && e.status === 409);
  assert.equal(calls[1].init.headers['X-CSRF-Token'], 'tok');
  assert.equal(calls[1].init.method, 'PUT');
  await api.listMessages(5, { before: 7 });
  assert.equal(calls[2].url, '/api/conversations/5/messages?before=7');
});

test('http client refetches on live events and after a reconnect', () => {
  const handlers = {};
  let closed = false;
  class FakeSource {
    addEventListener(name, fn) { handlers[name] = fn; }
    close() { closed = true; }
  }
  let changes = 0;
  const stop = createHttpApi({ EventSourceImpl: FakeSource }).subscribe(() => { changes += 1; });
  handlers.open();
  assert.equal(changes, 0);
  handlers['message.created']();
  handlers.error();
  handlers.open();
  assert.equal(changes, 2);
  stop();
  assert.equal(closed, true);
});

test('a contact without name shows the phone, else Unnamed contact', () => {
  assert.equal(contactName({ name: 'Avery', phone: '5551999' }), 'Avery');
  assert.equal(contactName({ name: '  ', phone: '5551999' }), '5551999');
  assert.equal(contactName({ name: '', phone: null }), 'Unnamed contact');
});

test('US and international numbers are formatted only for display', () => {
  assert.equal(formatPhone('+16085550100'), '+1 608 555-0100');
  assert.equal(phoneForApi('+1 608 555-0100'), '+16085550100');
  assert.equal(formatPhone('+5553999990000'), '+55 53 99999-0000');
  assert.equal(formatPhone('+55 53 99999-0000'), '+55 53 99999-0000');
  assert.equal(formatPhone('5551999'), '5551999');
  assert.equal(phoneForApi('+55 53 99999-0000'), '+5553999990000');
  assert.equal(phoneForApi('5551990000001'), '+5551990000001');
});

test('same phone ignores visual spacing', () => {
  assert.equal(samePhone('5551990000001', '+55 51 99000-0001'), true);
  assert.equal(samePhone('+5553999990000', '+55 53 99999-0000'), true);
  assert.equal(samePhone('5551990000001', '5551990000002'), false);
  assert.equal(samePhone('', '+5553999990000'), false);
});

const STAGES = [
  { id: 2, key: 'qualifying', name: 'Qualifying' },
  { id: 3, key: 'proposal', name: 'Proposal' },
];

test('pending notice follows the open conversation and its stage move', () => {
  const proposals = [
    { id: 1, status: 'pending', action: 'move_stage', before: { stage_id: 2 }, after: { stage_id: 3 }, deal: { conversation_id: 7 } },
    { id: 2, status: 'pending', action: 'move_stage', before: { stage_id: 2 }, after: { stage_id: 3 }, deal: { conversation_id: 8 } },
    { id: 3, status: 'approved', action: 'move_stage', before: { stage_id: 2 }, after: { stage_id: 3 }, deal: { conversation_id: 7 } },
  ];
  assert.equal(pendingNotice(9, proposals, STAGES), null);
  const notice = pendingNotice(7, proposals, STAGES);
  assert.equal(notice.count, 1);
  assert.equal(notice.fromKey, 'qualifying');
  assert.equal(notice.toKey, 'proposal');
  assert.equal(notice.href, '/agent');
  assert.equal(pendingNotice(7, [], STAGES), null);
  const countOnly = pendingNotice(7, [{ status: 'pending', action: 'set_value', before: {}, after: {}, deal: { conversation_id: 7 } }], STAGES);
  assert.equal(countOnly.count, 1);
  assert.equal(countOnly.fromKey, '');
  assert.equal(countOnly.toKey, '');
});
