// DOM view for the conversations screen (D2), using the D0 classes plus conversations.css.
// Framework-free: mount it from React with a ref and call destroy() on unmount.
import {
  authorLabel, canSend, contactName, errorText, filterConversations, formatRemaining, mergeMessages, modeAction,
  olderCursor, preview, sendBlock, sortConversations, statusLabel, upsertConversation, windowState,
} from './logic.js';

function el(doc, tag, attrs = {}, ...kids) {
  const n = doc.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === false || v == null) continue;
    if (k === 'class') n.className = v;
    else if (k === 'value') n.value = v;
    else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v === true ? '' : String(v));
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) n.append(kid);
  return n;
}

// Same output as initials() and timeShort() in lib/format.ts, which plain JS cannot import.
const initials = (name) => name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join('');
const timeShort = (iso) => new Intl.DateTimeFormat('pt-BR', { hour: '2-digit', minute: '2-digit', timeZone: 'America/Sao_Paulo' }).format(new Date(iso));

/**
 * Mount the screen. `api` is createFakeApi() or createHttpApi().
 * The WhatsApp simulator sits beside the thread when `simulator` is true.
 */
export async function mountConversations(root, api, { simulator = false, recordedReplies = false, now = () => Date.now() } = {}) {
  const doc = root.ownerDocument;
  const state = {
    list: [], messages: [], selected: null, older: null, error: '', query: '', busy: false,
    loadingList: true, listLoaded: false, loadingThread: false, restoreOlder: false, shown: null,
    pane: 'list', // narrow screens show one of 'list', 'thread' or 'sim'
    drafts: new Map(), // one draft per conversation, so text never reaches the wrong contact
    sim: { phone: '5551990000001', body: '' },
  };

  async function run(task) {
    try {
      await task();
      state.error = '';
    } catch (e) {
      state.error = errorText(e.code);
    }
    render();
  }

  async function reload() {
    state.list = sortConversations(await api.listConversations());
    state.loadingList = false;
    state.listLoaded = true;
    const id = state.selected;
    if (id == null) return;
    const page = await api.listMessages(id);
    // The person may have opened another conversation while we waited.
    if (state.selected === id) state.messages = mergeMessages(state.messages, page);
  }

  const refresh = () => run(async () => {
    try {
      await reload();
    } finally {
      state.loadingList = false;
    }
  });

  const byKey = (key) => root.querySelector(`[data-key="${key}"]`);

  // Switch the pane and move the focus to where the person continues.
  function show(pane, focusKey) {
    state.pane = pane;
    render();
    const target = byKey(focusKey);
    if (target?.getClientRects().length) target.focus();
  }

  function select(id) {
    state.selected = id;
    state.messages = [];
    state.older = null;
    state.error = '';
    state.loadingThread = true;
    show('thread', 'back');
    return run(async () => {
      try {
        const page = await api.listMessages(id);
        if (state.selected !== id) return;
        state.messages = mergeMessages(state.messages, page);
        state.older = olderCursor(page);
      } finally {
        if (state.selected === id) state.loadingThread = false;
      }
    });
  }

  function loadOlder() {
    const id = state.selected;
    return run(async () => {
      const page = await api.listMessages(id, { before: state.older });
      if (state.selected !== id) return;
      state.messages = mergeMessages(state.messages, page);
      state.older = olderCursor(page);
      state.restoreOlder = true;
    });
  }

  async function act(task) {
    if (state.busy) return;
    state.busy = true;
    render();
    await run(async () => {
      try {
        await task();
      } catch (e) {
        // 409: the screen is stale. Refetch so it shows the real mode and window.
        if (e.status === 409) await reload().catch(() => {});
        throw e;
      } finally {
        state.busy = false;
      }
    });
  }

  const toggleMode = (c) => act(async () => {
    const updated = await api.setMode(c.id, { mode: modeAction(c).next });
    state.list = sortConversations(upsertConversation(state.list, updated));
  });

  function send(c) {
    const draft = state.drafts.get(c.id) ?? '';
    if (!canSend(c, draft, now())) return undefined;
    return act(async () => {
      const m = await api.sendMessage(c.id, { body: draft.trim() });
      state.drafts.delete(c.id);
      if (state.selected === c.id) state.messages = mergeMessages(state.messages, [m]);
      state.list = sortConversations(upsertConversation(state.list, { ...c, last_message: m }));
    });
  }

  function simulate() {
    const { phone, body } = state.sim;
    if (!body.trim()) return undefined;
    return run(async () => {
      await api.simulateMessage({ phone: phone.trim(), body: body.trim() });
      state.sim.body = '';
      await reload();
    });
  }

  const skeletons = (tag) => [0, 1, 2].map(() => el(doc, tag, { class: 'cx-skeleton', 'aria-hidden': 'true' }));

  function listItems() {
    if (state.loadingList) return [el(doc, 'li', { class: 'cx-sr', role: 'status' }, 'Carregando conversas'), ...skeletons('li')];
    const items = filterConversations(state.list, { text: state.query });
    // "No conversations" is only true after the server has answered.
    if (!state.listLoaded) return [el(doc, 'li', { class: 'cx-empty' }, 'Não foi possível carregar as conversas.')];
    if (!items.length) return [el(doc, 'li', { class: 'cx-empty' }, 'Nenhuma conversa.')];
    return items.map((c) => el(doc, 'li', { 'aria-current': c.id === state.selected ? 'true' : 'false' },
      el(doc, 'a', { href: `#conversa-${c.id}`, 'data-key': `conv-${c.id}`, onclick: (ev) => { ev.preventDefault(); select(c.id); } },
        el(doc, 'span', { class: 'cx-avatar', 'aria-hidden': 'true' }, initials(contactName(c.contact))),
        el(doc, 'div', {}, el(doc, 'strong', {}, contactName(c.contact)), el(doc, 'p', {}, preview(c))),
        el(doc, 'span', { class: 'cx-tags' },
          el(doc, 'span', { class: 'cx-badge', 'data-tone': c.mode === 'human' ? 'human' : 'agent' },
            c.mode === 'human' ? 'Atendente' : 'Agente'),
          c.contact.opted_out ? el(doc, 'span', { class: 'cx-badge', 'data-tone': 'risk' }, 'Pediu para sair') : null))));
  }

  function listView() {
    const list = el(doc, 'ul', { class: 'cx-list', 'aria-label': 'Conversas' }, listItems());
    return el(doc, 'div', { class: 'cx-side' },
      simulator ? el(doc, 'button', { type: 'button', class: 'cx-btn cx-narrow', 'data-size': 'sm', 'data-key': 'open-sim',
        onclick: () => show('sim', 'sim-back') }, 'Abrir simulador') : null,
      narrowError('retry-list'),
      el(doc, 'input', { type: 'search', 'data-key': 'search', 'aria-label': 'Buscar por nome ou telefone', placeholder: 'Buscar', value: state.query,
        oninput: (ev) => { state.query = ev.target.value; list.replaceChildren(...listItems()); } }),
      list);
  }

  function bubble(m) {
    return el(doc, 'div', { class: 'cx-bubble', 'data-author': m.author, 'data-status': m.status },
      m.author === 'agent' ? el(doc, 'span', { class: 'cx-badge', 'data-tone': 'agent' }, 'Agente') : null,
      el(doc, 'div', {}, m.body),
      m.sources.length ? el(doc, 'div', { class: 'cx-sources' }, el(doc, 'strong', {}, 'Fontes'),
        m.sources.map((s) => el(doc, 'q', {}, `${s.document_title}: ${s.quote}`))) : null,
      m.status === 'failed' ? el(doc, 'span', { class: 'cx-bubble-error' }, 'Não enviada') : null,
      el(doc, 'time', { datetime: m.created_at }, `${timeShort(m.created_at)} · ${authorLabel(m)} · ${statusLabel(m)}`));
  }

  // On a narrow screen the thread is hidden, so the other panes repeat the error.
  const narrowError = (key) => (state.error ? el(doc, 'div', { class: 'cx-narrow' }, errorView(key)) : null);

  function errorView(key = 'retry') {
    return state.error ? el(doc, 'p', { class: 'cx-notice', 'data-tone': 'risk', role: 'alert' }, state.error,
      el(doc, 'button', { type: 'button', class: 'cx-btn', 'data-size': 'sm', 'data-key': key, onclick: refresh }, 'Atualizar')) : null;
  }

  function threadView() {
    const c = state.list.find((x) => x.id === state.selected);
    if (!c) return el(doc, 'section', { class: 'cx-thread' }, errorView(), el(doc, 'p', { class: 'cx-empty' }, 'Escolha uma conversa.'));
    const block = sendBlock(c, now());
    const win = windowState(c, now());
    let button;
    const syncButton = () => { button.disabled = state.busy || !canSend(c, state.drafts.get(c.id), now()); };
    button = el(doc, 'button', { type: 'submit', class: 'cx-btn', 'data-variant': 'primary', 'data-key': 'send' }, 'Enviar');
    syncButton();
    return el(doc, 'section', { class: 'cx-thread', 'aria-label': `Conversa com ${contactName(c.contact)}` },
      el(doc, 'header', { class: 'cx-thread-head' },
        el(doc, 'button', { type: 'button', class: 'cx-btn cx-narrow', 'data-size': 'sm', 'data-key': 'back',
          onclick: () => show('list', `conv-${c.id}`) }, 'Voltar'),
        el(doc, 'div', {},
          el(doc, 'div', { class: 'cx-thread-title' },
            el(doc, 'strong', {}, contactName(c.contact))),
          el(doc, 'div', { class: 'cx-sub' }, win.open ? `Janela aberta: ${formatRemaining(win.remainingMs)}` : 'Janela fechada')),
        el(doc, 'button', { type: 'button', class: 'cx-btn', 'data-size': 'sm', 'data-key': 'mode', disabled: state.busy, onclick: () => toggleMode(c) }, modeAction(c).label)),
      el(doc, 'div', { class: 'cx-msgs', role: 'log', 'aria-live': 'polite' },
        state.older != null ? el(doc, 'button', { type: 'button', class: 'cx-btn', 'data-size': 'sm', 'data-key': 'older', onclick: loadOlder }, 'Ver anteriores') : null,
        state.loadingThread
          ? [el(doc, 'p', { class: 'cx-sr', role: 'status' }, 'Carregando mensagens'), ...skeletons('div')]
          : state.messages.map(bubble)),
      errorView(),
      block ? el(doc, 'p', { class: 'cx-banner', 'data-block': block.code, 'data-tone': block.code === 'agent_mode' ? null : 'risk' }, block.text) : null,
      el(doc, 'form', { class: 'cx-composer', onsubmit: (ev) => { ev.preventDefault(); send(c); } },
        el(doc, 'textarea', { 'aria-label': 'Mensagem', 'data-key': `draft-${c.id}`, disabled: block !== null, maxlength: 4096, rows: 1,
          value: state.drafts.get(c.id) ?? '',
          oninput: (ev) => { state.drafts.set(c.id, ev.target.value); syncButton(); } }),
        button));
  }

  function simulatorView() {
    const button = el(doc, 'button', { type: 'submit', class: 'cx-btn', 'data-key': 'sim-send', disabled: !state.sim.body.trim() }, 'Enviar como cliente');
    return el(doc, 'aside', { class: 'cx-simulator', 'aria-label': 'Simulador de WhatsApp' },
      el(doc, 'button', { type: 'button', class: 'cx-btn cx-narrow', 'data-size': 'sm', 'data-key': 'sim-back',
        onclick: () => show('list', 'open-sim') }, 'Voltar'),
      narrowError('retry-sim'),
      el(doc, 'strong', {}, 'Simulador de WhatsApp', el(doc, 'span', { class: 'cx-demo' }, 'DEMO')),
      el(doc, 'form', { onsubmit: (ev) => { ev.preventDefault(); simulate(); } },
        el(doc, 'label', {}, 'Telefone do cliente',
          el(doc, 'input', { 'data-key': 'sim-phone', inputmode: 'tel', value: state.sim.phone, oninput: (ev) => { state.sim.phone = ev.target.value; } })),
        el(doc, 'label', {}, 'Mensagem do cliente',
          el(doc, 'textarea', { 'data-key': 'sim-body', maxlength: 4096, value: state.sim.body, oninput: (ev) => { state.sim.body = ev.target.value; button.disabled = !ev.target.value.trim(); } })),
        button,
        el(doc, 'small', {}, 'Escreva a mensagem para enviar.')));
  }

  function render() {
    // Rebuilding the DOM must not throw the keyboard user out of the field.
    const active = root.contains(doc.activeElement) ? doc.activeElement : null;
    const key = active?.getAttribute('data-key');
    const caret = active && 'selectionStart' in active ? [active.selectionStart, active.selectionEnd] : null;
    const oldLog = root.querySelector('.cx-msgs');
    const sameThread = state.shown === state.selected;
    const scroll = oldLog && sameThread
      ? { top: oldLog.scrollTop, fromBottom: oldLog.scrollHeight - oldLog.scrollTop, atBottom: oldLog.scrollHeight - oldLog.scrollTop - oldLog.clientHeight < 8 }
      : null;
    const listTop = root.querySelector('.cx-list')?.scrollTop ?? 0;
    root.replaceChildren(
      // Outside the panes, so a narrow screen shows it on every one of them.
      el(doc, 'div', { class: 'cx-head' }, el(doc, 'h1', {}, 'Conversas'),
        recordedReplies ? el(doc, 'div', { class: 'cx-notice', 'data-tone': 'warn', role: 'status', 'data-key': 'recorded' }, 'Resposta gravada, sem IA') : null),
      el(doc, 'div', { class: 'cx-chat', 'data-sim': simulator, 'data-pane': state.pane }, listView(), threadView(), simulator ? simulatorView() : null));
    root.querySelector('.cx-list').scrollTop = listTop;
    const next = key ? root.querySelector(`[data-key="${key}"]`) : null;
    if (next) {
      next.focus();
      if (caret && caret[0] != null) next.setSelectionRange(...caret);
    }
    const log = root.querySelector('.cx-msgs');
    if (log) {
      // Keep the reading position; follow new messages only when already at the end.
      if (scroll && state.restoreOlder) log.scrollTop = log.scrollHeight - scroll.fromBottom;
      else if (scroll && !scroll.atBottom) log.scrollTop = scroll.top;
      else log.scrollTop = log.scrollHeight;
    }
    state.restoreOlder = false;
    // While loading there is nothing to keep, so the loaded thread opens at the end.
    state.shown = state.loadingThread ? null : state.selected;
  }

  // Crossing the breakpoint hides controls. Move the focus only when the CSS hid the one that had it.
  const narrow = doc.defaultView.matchMedia('(max-width: 760px)'); // same width as conversations.css
  const visible = (node) => node?.getClientRects().length > 0;
  let focused = null; // kept because the browser may drop the focus before the media event
  const onFocusIn = (ev) => { focused = ev.target; };
  const onFocusOut = (ev) => { if (visible(ev.target)) focused = null; }; // the person left it
  function onBreakpoint() {
    const active = doc.activeElement;
    const held = active && active !== doc.body ? active : focused;
    if (!held?.isConnected || !root.contains(held) || visible(held)) return;
    const next = narrow.matches
      ? { list: 'search', thread: 'back', sim: 'sim-back' }[state.pane]
      : {
        back: `conv-${state.selected}`, 'sim-back': 'sim-body', 'open-sim': 'sim-body',
        'retry-list': 'retry', 'retry-sim': 'retry',
      }[held.getAttribute('data-key')];
    (visible(byKey(next)) ? byKey(next) : byKey('search'))?.focus();
  }
  root.addEventListener('focusin', onFocusIn);
  root.addEventListener('focusout', onFocusOut);
  narrow.addEventListener('change', onBreakpoint);

  const unsubscribe = api.subscribe?.(refresh);
  render();
  await refresh();
  const destroy = () => {
    narrow.removeEventListener('change', onBreakpoint);
    root.removeEventListener('focusin', onFocusIn);
    root.removeEventListener('focusout', onFocusOut);
    unsubscribe?.();
  };
  return { state, refresh, select, render, destroy };
}
