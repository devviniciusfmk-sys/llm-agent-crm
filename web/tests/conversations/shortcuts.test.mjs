import { createDemoApi, DEMO_NOW } from '../../src/demo/api.js';
import test from 'node:test';
import assert from 'node:assert/strict';
import { createFakeApi } from '../../src/conversations/fakeApi.js';
import { mountConversations } from '../../src/conversations/view.js';

function makeDoc() {
  let active = null;
  const doc = {
    documentElement: { lang: 'en' },
    createElement: (name) => node(name),
    createElementNS: (_ns, name) => node(name),
    defaultView: {
      listeners: {},
      addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); },
      removeEventListener() {},
      matchMedia() { return { matches: false, addEventListener() {}, removeEventListener() {} }; },
    },
  };
  function node(name) {
    const el = {
      nodeType: 1, tagName: String(name).toUpperCase(), className: '', value: '',
      attrs: new Map(), listeners: {}, kids: [], parent: null,
      selectionStart: 0, selectionEnd: 0, scrollTop: 0, scrollHeight: 0, clientHeight: 0,
      setAttribute(k, v) { this.attrs.set(k, String(v)); },
      getAttribute(k) { return this.attrs.get(k) ?? null; },
      addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); },
      append(...items) {
        for (const item of items) {
          const child = typeof item === 'string' ? { nodeType: 3, text: String(item), kids: [], parent: this } : item;
          child.parent = this;
          this.kids.push(child);
        }
      },
      replaceChildren(...items) { this.kids = []; this.append(...items); },
      replaceWith(next) {
        const parent = this.parent;
        if (!parent) return;
        const index = parent.kids.indexOf(this);
        next.parent = parent;
        if (index >= 0) parent.kids.splice(index, 1, next);
        this.parent = null;
      },
      focus() { active = this; },
      setSelectionRange() {},
      getClientRects() { return [{ width: 44, height: 44 }]; },
      toggleAttribute(name, on) { if (on) this.attrs.set(name, ''); else this.attrs.delete(name); },
      contains(other) { let cur = other; while (cur) { if (cur === this) return true; cur = cur.parent; } return false; },
      querySelector(sel) {
        const all = [];
        const walk = (n) => { all.push(n); for (const kid of n.kids || []) walk(kid); };
        walk(this);
        if (sel.startsWith('[data-key="') && sel.endsWith('"]')) {
          const key = sel.slice(11, -2);
          return all.find((n) => n.attrs?.get('data-key') === key) || null;
        }
        if (sel.startsWith('.')) {
          const cls = sel.slice(1);
          return all.find((n) => String(n.className || '').split(/\s+/).includes(cls)) || null;
        }
        return null;
      },
    };
    el.ownerDocument = doc;
    return el;
  }
  Object.defineProperty(doc, 'activeElement', { get: () => active });
  const root = node('div');
  const textOf = (n) => {
    const parts = [];
    const walk = (x) => { if (x?.nodeType === 3) parts.push(x.text); for (const kid of x?.kids || []) walk(kid); };
    walk(n);
    return parts.join('');
  };
  return { root, textOf };
}

const CUSTOMER_QUESTION = 'Hi, how many years does the panel warranty cover?';

test('shortcuts stay on the open contact and manual send keeps its own number', async () => {
  const { root, textOf } = makeDoc();
  const api = createFakeApi();
  const real = api.simulateMessage.bind(api);
  const calls = [];
  api.simulateMessage = async (payload) => {
    calls.push(payload);
    return real(payload);
  };
  const screen = await mountConversations(root, api, { simulator: true });
  const phone = () => root.querySelector('[data-key="sim-phone"]');
  const tap = () => root.querySelector('[data-key="tap-0"]');
  const typePhone = (value) => {
    const field = phone();
    field.value = value;
    field.listeners.input[0]({ target: field });
  };

  assert.equal(phone().value, '+1 608 555-0199');
  const taps = () => root.querySelector('[data-key="taps"]');
  assert.equal(textOf(taps()).includes('Send with one tap'), true);
  assert.equal(textOf(tap()), 'What warranty do the panels have?');
  assert.equal(textOf(root.querySelector('[data-key="tap-1"]')), 'Please send the proposal, my electric bill is $180 a month.');
  assert.equal(textOf(root.querySelector('[data-key="tap-2"]')), 'I want to talk to a person');
  const demoClick = tap().listeners.click[0];
  typePhone('+1 608 555-0102');
  assert.equal(tap(), null, 'leaving the demo number removes the walkthrough shortcuts');
  await demoClick();
  assert.equal(calls.length, 0, 'the demo shortcut does not send after the number changes');
  typePhone('+1 608 555-0199');
  await tap().listeners.click[0]();
  assert.deepEqual(calls.at(-1), {
    phone: '+16085550199',
    body: 'What warranty do the panels have?',
    name: 'Demo Customer',
  });

  const draft = root.querySelector('[data-key="sim-body"]');
  draft.value = 'private message';
  draft.listeners.input[0]({ target: draft });
  await draft.parent.parent.listeners.submit[0]({ preventDefault() {} });
  assert.deepEqual(calls.at(-1), { phone: '+16085550199', body: 'private message', name: 'Demo Customer' });

  await screen.select(1);
  assert.equal(tap(), null, 'conversation A does not offer shortcuts for the demo destination');
  typePhone('+1 608 555-0102');
  assert.equal(tap(), null, 'conversation A offers nothing when the destination is contact B');

  typePhone('+1 608 555-0101');
  assert.equal(textOf(tap()), CUSTOMER_QUESTION);
  await tap().listeners.click[0]();
  assert.deepEqual(calls.at(-1), { phone: '+16085550101', body: CUSTOMER_QUESTION });

  const stale = tap();
  const staleClick = stale.listeners.click[0];
  typePhone('+1 608 555-0102');
  assert.equal(tap(), null, 'editing the destination after render removes the shortcut');
  const sent = calls.length;
  await staleClick();
  assert.equal(calls.length, sent, 'the old shortcut does not send after the number changes');

  typePhone('+1 608 555-0101');
  const beforeSwitch = tap();
  const switchClick = beforeSwitch.listeners.click[0];
  await screen.select(2);
  assert.equal(tap(), null, 'opening another conversation drops the previous shortcuts');
  await switchClick();
  assert.equal(calls.length, sent, 'a shortcut from the previous conversation does not send');

  screen.destroy();
});

test('a long shortcut keeps the full line and the approval bar uses that conversation', async () => {
  const { root, textOf } = makeDoc();
  const api = createFakeApi();
  const long = 'Please send the proposal. My electric bill is $180 a month and I need the full timeline for installing the panels on the roof.';
  api.listProposals = async () => [{
    id: 9, status: 'pending', action: 'move_stage',
    before: { stage_id: 2 }, after: { stage_id: 3 },
    deal: { id: 4, conversation_id: 1 },
  }];
  api.board = async () => ({ stages: [
    { id: 2, key: 'qualifying', name: 'Qualifying' },
    { id: 3, key: 'proposal', name: 'Proposal' },
  ] });
  const screen = await mountConversations(root, api, { simulator: true });
  await screen.select(1);
  const phone = root.querySelector('[data-key="sim-phone"]');
  phone.value = '+1 608 555-0101';
  phone.listeners.input[0]({ target: phone });
  await api.simulateMessage({ phone: '+16085550101', body: long });
  await screen.refresh();
  const taps = root.querySelector('[data-key="taps"]');
  assert.equal(textOf(taps).includes(long), true);
  const label = taps.querySelector('.cx-tap-text');
  assert.equal(label.className.includes('cx-tap-text'), true);
  const pending = root.querySelector('[data-key="pending"]');
  assert.equal(pending.getAttribute('href'), '/agent');
  assert.equal(textOf(pending).includes('1 to approve'), true);
  assert.equal(textOf(pending).includes('Qualifying'), true);
  assert.equal(textOf(pending).includes('Proposal'), true);
  const source = root.querySelector('.cx-source-btn');
  assert.equal(source.className, 'cx-source-btn');
  assert.equal(source.getAttribute('aria-expanded'), 'false');
  assert.equal(textOf(source).includes('Sources'), true);
  assert.equal(textOf(source).includes('Example Solar panel warranty'), true);
  screen.destroy();
});

test('English conversations show the recording notice, author, original messages and mode action', async () => {
  const { root, textOf } = makeDoc();
  const api = createDemoApi();
  const chat = (await api.listConversations()).find(c => c.contact.name === 'Grace Kim');
  assert.ok(chat);
  const screen = await mountConversations(root, api, { simulator: true, recordedReplies: true, now: () => DEMO_NOW });
  assert.equal(textOf(root.querySelector('[data-key="recorded"]')), 'Recorded reply, no AI');
  const row = textOf(root.querySelector(`[data-key="conv-${chat.id}"]`));
  assert.equal(row.includes('Agent: '), true);
  assert.deepEqual(row.match(/Agent\p{L}+: /gu) ?? [], []);
  assert.equal(row.includes('Could you share a recent bill?'), true);
  await screen.select(chat.id);
  const bodies = [];
  const walk = (n) => {
    if (String(n.className || '').split(/\s+/).includes('cx-bubble')) bodies.push(textOf(n));
    for (const kid of n.kids || []) walk(kid);
  };
  walk(root);
  assert.equal(bodies.join('\n').includes('What do you need to size a system for my home?'), true);
  assert.equal(textOf(root.querySelector('[data-key="mode"]')), 'Take over conversation');
  screen.destroy();
});
