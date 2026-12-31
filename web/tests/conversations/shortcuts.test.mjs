import test from 'node:test';
import assert from 'node:assert/strict';
import { createFakeApi } from '../../src/conversations/fakeApi.js';
import { mountConversations } from '../../src/conversations/view.js';
import { setLanguage } from '../../src/lib/i18n.js';

function makeDoc() {
  let active = null;
  const doc = {
    documentElement: { lang: 'pt' },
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

const MARINA = 'Oi, a garantia do painel cobre quantos anos?';

test('shortcuts stay on the open contact and manual send keeps its own number', async () => {
  setLanguage('pt');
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

  assert.equal(phone().value, '+55 53 99999-0000');
  const taps = () => root.querySelector('[data-key="taps"]');
  assert.equal(textOf(taps()).includes('Enviar com um toque'), true);
  assert.equal(textOf(tap()), 'Qual é a garantia dos painéis?');
  assert.equal(textOf(root.querySelector('[data-key="tap-1"]')), 'Pode mandar a proposta, minha conta é 600 reais.');
  assert.equal(textOf(root.querySelector('[data-key="tap-2"]')), 'quero falar com um atendente');
  const demoClick = tap().listeners.click[0];
  typePhone('+55 51 99000-0002');
  assert.equal(tap(), null, 'leaving the demo number removes the walkthrough shortcuts');
  await demoClick();
  assert.equal(calls.length, 0, 'the demo shortcut does not send after the number changes');
  typePhone('+55 53 99999-0000');
  await tap().listeners.click[0]();
  assert.deepEqual(calls.at(-1), {
    phone: '+5553999990000',
    body: 'Qual é a garantia dos painéis?',
    name: 'Cliente DEMO',
  });

  const draft = root.querySelector('[data-key="sim-body"]');
  draft.value = 'mensagem privada';
  draft.listeners.input[0]({ target: draft });
  await draft.parent.parent.listeners.submit[0]({ preventDefault() {} });
  assert.deepEqual(calls.at(-1), { phone: '+5553999990000', body: 'mensagem privada', name: 'Cliente DEMO' });

  await screen.select(1);
  assert.equal(tap(), null, 'conversation A does not offer shortcuts for the demo destination');
  typePhone('+55 51 99000-0002');
  assert.equal(tap(), null, 'conversation A offers nothing when the destination is contact B');

  typePhone('+55 51 99000-0001');
  assert.equal(textOf(tap()), MARINA);
  await tap().listeners.click[0]();
  assert.deepEqual(calls.at(-1), { phone: '+5551990000001', body: MARINA });

  const stale = tap();
  const staleClick = stale.listeners.click[0];
  typePhone('+55 51 99000-0002');
  assert.equal(tap(), null, 'editing the destination after render removes the shortcut');
  const sent = calls.length;
  await staleClick();
  assert.equal(calls.length, sent, 'the old shortcut does not send after the number changes');

  typePhone('+55 51 99000-0001');
  const beforeSwitch = tap();
  const switchClick = beforeSwitch.listeners.click[0];
  await screen.select(2);
  assert.equal(tap(), null, 'opening another conversation drops the previous shortcuts');
  await switchClick();
  assert.equal(calls.length, sent, 'a shortcut from the previous conversation does not send');

  screen.destroy();
  setLanguage('pt');
});

test('a long shortcut keeps the full line and the approval bar uses that conversation', async () => {
  const { root, textOf } = makeDoc();
  const api = createFakeApi();
  const long = 'Pode mandar a proposta, minha conta é 600 reais e preciso do prazo completo da instalação no telhado.';
  api.listProposals = async () => [{
    id: 9, status: 'pending', action: 'move_stage',
    before: { stage_id: 2 }, after: { stage_id: 3 },
    deal: { id: 4, conversation_id: 1 },
  }];
  api.board = async () => ({ stages: [
    { id: 2, key: 'qualifying', name: 'Qualifying' },
    { id: 3, key: 'proposal', name: 'Proposal' },
  ] });
  setLanguage('pt');
  const screen = await mountConversations(root, api, { simulator: true });
  await screen.select(1);
  const phone = root.querySelector('[data-key="sim-phone"]');
  phone.value = '+55 51 99000-0001';
  phone.listeners.input[0]({ target: phone });
  await api.simulateMessage({ phone: '+5551990000001', body: long });
  await screen.refresh();
  const taps = root.querySelector('[data-key="taps"]');
  assert.equal(textOf(taps).includes(long), true);
  const label = taps.querySelector('.cx-tap-text');
  assert.equal(label.className.includes('cx-tap-text'), true);
  const pending = root.querySelector('[data-key="pending"]');
  assert.equal(pending.getAttribute('href'), '/aprovacoes');
  assert.equal(textOf(pending).includes('1 para aprovar'), true);
  assert.equal(textOf(pending).includes('Qualificando'), true);
  assert.equal(textOf(pending).includes('Proposta'), true);
  const source = root.querySelector('.cx-source-btn');
  assert.equal(source.className, 'cx-source-btn');
  assert.equal(source.getAttribute('aria-expanded'), 'false');
  assert.equal(textOf(source).includes('Fontes'), true);
  assert.equal(textOf(source).includes('Garantia Sol do Pampa'), true);
  screen.destroy();
  setLanguage('pt');
});

test('english chrome translates the notice and the list prefix only', async () => {
  const { root, textOf } = makeDoc();
  const api = createFakeApi();
  setLanguage('en');
  const screen = await mountConversations(root, api, { simulator: true, recordedReplies: true });
  assert.equal(textOf(root.querySelector('[data-key="recorded"]')), 'Recorded reply, no AI');
  const row = textOf(root.querySelector('[data-key="conv-1"]'));
  assert.equal(row.includes('Agent: '), true);
  assert.equal(row.includes('Agente: '), false);
  assert.equal(row.includes('A garantia do painel é de 12 anos contra defeito de fabricação (DEMO).') || row.includes('garantia do painel'), true);
  await screen.select(1);
  const bodies = [];
  const walk = (n) => {
    if (String(n.className || '').split(/\s+/).includes('cx-bubble')) bodies.push(textOf(n));
    for (const kid of n.kids || []) walk(kid);
  };
  walk(root);
  assert.equal(bodies.join('\n').includes('Oi, a garantia do painel cobre quantos anos?'), true);
  assert.equal(textOf(root.querySelector('[data-key="mode"]')), 'Take over conversation');
  screen.destroy();
  setLanguage('pt');
});
