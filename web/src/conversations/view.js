// DOM view for the conversations screen (D2), using the D0 classes plus conversations.css.
// Framework-free: mount it from React with a ref and call destroy() on unmount.
import {
  authorLabel, canSend, contactName, errorText, filterConversations, formatPhone, formatRemaining, mergeMessages, modeAction,
  olderCursor, pendingNotice, phoneForApi, preview, samePhone, sendBlock, sortConversations, statusLabel, upsertConversation, windowState,
} from './logic.js';

// Walkthrough contact in demo/seed/seed.py. The screen shows the number with spaces; the API receives it compact.
const DEMO_PHONE = '+5553999990000';
const DEMO_NAME = 'Cliente DEMO';
// The three lines of the README walkthrough, the same ones drawn on the simulator.
// They appear only while no conversation is open and the destination is still this number.
const WALKTHROUGH_LINES = [
  'Qual é a garantia dos painéis?',
  'Pode mandar a proposta, minha conta é 600 reais.',
  'quero falar com um atendente',
];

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
export const initials = (name) =>
  name.normalize('NFC').replace(/\([^()]*\)/g, ' ').split(/\s+/).filter((w) => /^\p{L}/u.test(w)).slice(0, 2).map((w) => [...w][0].toUpperCase()).join('');
const timeShort = (iso) => new Intl.DateTimeFormat('pt-BR', { hour: '2-digit', minute: '2-digit', timeZone: 'America/Sao_Paulo' }).format(new Date(iso));

/**
 * Mount the screen. `api` is createFakeApi() or createHttpApi().
 * The WhatsApp simulator sits beside the thread when `simulator` is true.
 */
export async function mountConversations(root, api, { simulator = false, recordedReplies = false, now = () => Date.now() } = {}) {
  const doc = root.ownerDocument;
  const win = doc.defaultView;
  const narrow = win.matchMedia('(max-width: 760px)'); // the only place with this width
  let getLanguage = null;
  const pageLanguage = () => {
    if (typeof getLanguage === 'function') {
      try {
        const value = getLanguage();
        if (value === 'en' || value === 'pt') return value;
      } catch { /* the page language below still decides */ }
    }
    return (doc.documentElement?.lang || '').toLowerCase().startsWith('en') ? 'en' : 'pt';
  };
  let text = (pt, en) => (pageLanguage() === 'en' ? en : pt);
  let stageName = (_key, fallback) => (fallback == null ? '' : String(fallback));
  try {
    const mod = await import('../lib/i18n.js');
    if (typeof mod.text === 'function') text = mod.text;
    if (typeof mod.getLanguage === 'function') getLanguage = mod.getLanguage;
    if (typeof mod.stageName === 'function') stageName = mod.stageName;
  } catch { /* D0 ships lib/i18n.js. Until then the html lang and crm:languagechange still switch labels. */ }
  const state = {
    list: [], messages: [], selected: null, older: null, error: '', errorCode: '', query: '', busy: false,
    loadingList: true, listLoaded: false, loadingThread: false, restoreOlder: false, shown: null,
    pane: 'list', // narrow screens show one of 'list', 'thread' or 'sim'
    narrow: narrow.matches, // updated only by onBreakpoint
    drafts: new Map(), // one draft per conversation, so text never reaches the wrong contact
    openSources: new Set(), // which citations are open; a language change must not close them
    proposals: [], stages: [],
    sim: { phone: DEMO_PHONE, body: '' },
  };

  async function run(task) {
    try {
      await task();
      state.error = '';
      state.errorCode = '';
    } catch (e) {
      state.errorCode = e.code || '';
      state.error = errorText(e.code);
    }
    render();
  }

  function shownError() {
    if (!state.error) return '';
    const en = {
      window_closed: 'The 24 h window closed.',
      opted_out: 'The contact asked to stop.',
      agent_mode: 'The conversation is with the agent. Take over before writing.',
    }[state.errorCode] || 'Could not finish. Try again.';
    return text(state.error, en);
  }

  function blockLabel(block) {
    const en = {
      opted_out: 'This contact asked to stop. Sending is not possible.',
      agent_mode: 'The agent is replying. Take over the conversation to write.',
      window_closed: 'The 24 h window closed. Only the customer can reopen the conversation.',
    }[block.code];
    return text(block.text, en || block.text);
  }

  async function loadNotice() {
    if (typeof api.listProposals !== 'function' || typeof api.board !== 'function') {
      state.proposals = [];
      state.stages = [];
      return;
    }
    try {
      const [proposals, board] = await Promise.all([api.listProposals('pending'), api.board()]);
      state.proposals = Array.isArray(proposals) ? proposals : [];
      state.stages = Array.isArray(board?.stages) ? board.stages : [];
    } catch {
      state.proposals = [];
      state.stages = [];
    }
  }

  async function reload() {
    state.list = sortConversations(await api.listConversations());
    state.loadingList = false;
    state.listLoaded = true;
    await loadNotice();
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
    state.errorCode = '';
    state.loadingThread = true;
    show('thread', 'back');
    return run(async () => {
      try {
        const page = await api.listMessages(id);
        if (state.selected !== id) return;
        state.messages = mergeMessages(state.messages, page);
        state.older = olderCursor(page);
        await loadNotice();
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
    if (state.busy) return undefined;
    const draft = state.drafts.get(c.id) ?? '';
    if (!canSend(c, draft, now())) return undefined;
    return act(async () => {
      const m = await api.sendMessage(c.id, { body: draft.trim() });
      state.drafts.delete(c.id);
      if (state.selected === c.id) state.messages = mergeMessages(state.messages, [m]);
      state.list = sortConversations(upsertConversation(state.list, { ...c, last_message: m }));
    });
  }

  function selectedConversation() {
    return state.list.find((item) => item.id === state.selected) ?? null;
  }

  // A shortcut may leave only for the lines currently offered for this destination.
  function shortcutAllowed(line) {
    return oneTouchLines().includes(line);
  }

  function simulate(body = state.sim.body, fromShortcut = false) {
    if (state.busy) return undefined;
    const message = String(body ?? '').trim();
    const phone = phoneForApi(state.sim.phone);
    if (!message) return undefined;
    // Checked again at send time: the button may belong to an older render.
    if (fromShortcut && !shortcutAllowed(message)) return undefined;
    return act(async () => {
      await api.simulateMessage(phone === DEMO_PHONE ? { phone, body: message, name: DEMO_NAME } : { phone, body: message });
      if (state.sim.body.trim() === message) state.sim.body = '';
      await reload();
    });
  }

  const skeletons = (tag) => [0, 1, 2].map(() => el(doc, tag, { class: 'cx-skeleton', 'aria-hidden': 'true' }));

  const modeName = (mode) => text(mode === 'human' ? 'Atendente' : 'Agente', mode === 'human' ? 'Teammate' : 'Agent');
  const authorEn = (author) => (author === 'customer' ? 'Customer' : author === 'agent' ? 'Agent' : 'Teammate');
  const listPreview = (c) => preview(c, 60, (m) => text(authorLabel(m), authorEn(m.author)));

  function listItems() {
    if (state.loadingList) return [el(doc, 'li', { class: 'cx-sr', role: 'status' }, text('Carregando conversas', 'Loading conversations')), ...skeletons('li')];
    const items = filterConversations(state.list, { text: state.query });
    // "No conversations" is only true after the server has answered.
    if (!state.listLoaded) return [el(doc, 'li', { class: 'cx-empty' }, text('Não foi possível carregar as conversas.', 'The conversations could not be loaded.'))];
    if (!items.length) return [el(doc, 'li', { class: 'cx-empty' }, text('Nenhuma conversa.', 'No conversations.'))];
    return items.map((c) => el(doc, 'li', { 'aria-current': c.id === state.selected ? 'true' : 'false' },
      el(doc, 'a', { href: `#conversa-${c.id}`, 'data-key': `conv-${c.id}`, onclick: (ev) => { ev.preventDefault(); select(c.id); } },
        el(doc, 'span', { class: 'cx-avatar', 'aria-hidden': 'true' }, initials(contactName(c.contact))),
        el(doc, 'div', {}, el(doc, 'strong', {}, contactName(c.contact)), el(doc, 'p', {}, listPreview(c))),
        el(doc, 'span', { class: 'cx-tags' },
          el(doc, 'span', { class: 'cx-badge', 'data-tone': c.mode === 'human' ? 'human' : 'agent' }, modeName(c.mode)),
          c.contact.opted_out ? el(doc, 'span', { class: 'cx-badge', 'data-tone': 'risk' }, text('Pediu para sair', 'Asked to stop')) : null))));
  }

  function listView() {
    const list = el(doc, 'ul', { class: 'cx-list', 'aria-label': text('Conversas', 'Conversations') }, listItems());
    return el(doc, 'div', { class: 'cx-side' },
      simulator ? el(doc, 'button', { type: 'button', class: 'cx-btn cx-narrow', 'data-size': 'sm', 'data-key': 'open-sim',
        onclick: () => show('sim', 'sim-back') }, text('Abrir simulador', 'Open simulator')) : null,
      narrowError('retry-list'),
      el(doc, 'input', { type: 'search', 'data-key': 'search', 'aria-label': text('Buscar por nome ou telefone', 'Search by name or phone'), placeholder: text('Buscar', 'Search'), value: state.query,
        oninput: (ev) => { state.query = ev.target.value; list.replaceChildren(...listItems()); } }),
      list);
  }

  function phoneIcon() {
    const svg = doc.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('width', '20');
    svg.setAttribute('height', '20');
    svg.setAttribute('aria-hidden', 'true');
    const path = doc.createElementNS('http://www.w3.org/2000/svg', 'path');
    path.setAttribute('d', 'M8 3.5h8a1.5 1.5 0 0 1 1.5 1.5v14a1.5 1.5 0 0 1-1.5 1.5H8A1.5 1.5 0 0 1 6.5 19V5A1.5 1.5 0 0 1 8 3.5z');
    path.setAttribute('fill', 'none');
    path.setAttribute('stroke', 'currentColor');
    path.setAttribute('stroke-width', '1.8');
    const line = doc.createElementNS('http://www.w3.org/2000/svg', 'path');
    line.setAttribute('d', 'M11 17.5h2');
    line.setAttribute('fill', 'none');
    line.setAttribute('stroke', 'currentColor');
    line.setAttribute('stroke-width', '1.8');
    line.setAttribute('stroke-linecap', 'round');
    svg.append(path, line);
    return svg;
  }

  function glyph(paths, className) {
    const svg = doc.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('width', '18');
    svg.setAttribute('height', '18');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('fill', 'none');
    if (className) svg.setAttribute('class', className);
    for (const d of paths) {
      const path = doc.createElementNS('http://www.w3.org/2000/svg', 'path');
      path.setAttribute('d', d);
      path.setAttribute('fill', 'none');
      path.setAttribute('stroke', 'currentColor');
      path.setAttribute('stroke-width', '1.8');
      path.setAttribute('stroke-linecap', 'round');
      path.setAttribute('stroke-linejoin', 'round');
      svg.append(path);
    }
    return svg;
  }

  function sourceSeal(m, s, index) {
    const key = `${m.id}:${index}`;
    const open = state.openSources.has(key);
    const quoteId = `quote-${m.id}-${index}`;
    return el(doc, 'div', { class: 'cx-source' },
      el(doc, 'button', {
        type: 'button',
        class: 'cx-source-btn',
        'data-key': `source-${m.id}-${index}`,
        'aria-expanded': open ? 'true' : 'false',
        'aria-controls': quoteId,
        onclick: () => {
          if (state.openSources.has(key)) state.openSources.delete(key);
          else state.openSources.add(key);
          render();
        },
      },
        glyph(['M7 3.5h7.5L19 8v12.5H7z', 'M14.5 3.8V8H19'], 'cx-source-ico'),
        el(doc, 'span', { class: 'cx-source-label' }, text('Fontes', 'Sources')),
        el(doc, 'span', { class: 'cx-source-rule', 'aria-hidden': 'true' }),
        el(doc, 'span', { class: 'cx-source-name' }, s.document_title),
        glyph(['M6 9.5l6 6 6-6'], 'cx-source-chev')),
      open ? el(doc, 'q', { id: quoteId }, s.quote) : null);
  }

  function bubble(m) {
    return el(doc, 'div', { class: 'cx-bubble', 'data-author': m.author, 'data-status': m.status },
      m.author === 'agent' ? el(doc, 'span', { class: 'cx-badge cx-agent-mark', 'data-tone': 'agent' },
        glyph(['M12 3l1.1 4.4L17.5 8.5 13.1 9.6 12 14 10.9 9.6 6.5 8.5 10.9 7.4z']),
        text(authorLabel(m), 'Agent')) : null,
      el(doc, 'div', {}, m.body),
      m.sources.length ? el(doc, 'div', { class: 'cx-sources' }, m.sources.map((s, index) => sourceSeal(m, s, index))) : null,
      m.status === 'failed' ? el(doc, 'span', { class: 'cx-bubble-error' }, text('Não enviada', 'Not sent')) : null,
      el(doc, 'time', { datetime: m.created_at }, `${timeShort(m.created_at)} · ${text(authorLabel(m), authorEn(m.author))} · ${text(statusLabel(m), statusEn(m.status))}`));
  }

  function statusEn(status) {
    return {
      queued: 'Queued', sent: 'Sent', delivered: 'Delivered', read: 'Read', failed: 'Failed', received: 'Received',
    }[status] || status;
  }

  // On a narrow screen the thread is hidden, so the other panes repeat the error.
  const narrowError = (key) => (state.error ? el(doc, 'div', { class: 'cx-narrow' }, errorView(key)) : null);

  function errorView(key = 'retry') {
    return state.error ? el(doc, 'p', { class: 'cx-notice', 'data-tone': 'risk', role: 'alert' }, shownError(),
      el(doc, 'button', { type: 'button', class: 'cx-btn', 'data-size': 'sm', 'data-key': key, onclick: refresh }, text('Atualizar', 'Refresh'))) : null;
  }

  function threadView() {
    const c = state.list.find((x) => x.id === state.selected);
    if (!c) return el(doc, 'section', { class: 'cx-thread' }, errorView(), el(doc, 'p', { class: 'cx-empty' }, text('Escolha uma conversa.', 'Choose a conversation.')));
    const block = sendBlock(c, now());
    const windowInfo = windowState(c, now());
    let button;
    const syncButton = () => { button.disabled = state.busy || !canSend(c, state.drafts.get(c.id), now()); };
    button = el(doc, 'button', { type: 'submit', class: 'cx-btn', 'data-variant': 'primary', 'data-key': 'send' }, text('Enviar', 'Send'));
    syncButton();
    const action = modeAction(c);
    const actionLabel = text(action.label, action.next === 'human' ? 'Take over conversation' : 'Return to the agent');
    const modeButton = el(doc, 'button', {
      type: 'button', class: 'cx-btn', 'data-variant': 'primary', 'data-key': 'mode', disabled: state.busy,
      onclick: () => toggleMode(c),
    }, actionLabel);
    return el(doc, 'section', { class: 'cx-thread', 'aria-label': `${text('Conversa com', 'Conversation with')} ${contactName(c.contact)}` },
      el(doc, 'header', { class: 'cx-thread-head' },
        el(doc, 'button', {
          type: 'button', class: 'cx-btn cx-icon-btn cx-narrow', 'data-key': 'back',
          'aria-label': text('Voltar', 'Back'),
          onclick: () => show('list', `conv-${c.id}`),
        }, glyph(['M15 6l-6 6 6 6'])),
        el(doc, 'div', { class: 'cx-thread-who' },
          el(doc, 'div', { class: 'cx-thread-title' },
            el(doc, 'strong', {}, contactName(c.contact))),
          el(doc, 'div', { class: 'cx-sub' }, windowInfo.open
            ? `${text('Janela aberta', 'Window open')}: ${formatRemaining(windowInfo.remainingMs)}`
            : text('Janela fechada', 'Window closed'))),
        simulator ? el(doc, 'button', {
          type: 'button', class: 'cx-btn cx-icon-btn cx-narrow', 'data-key': 'open-sim-thread',
          'aria-label': text('Abrir simulador', 'Open simulator'),
          onclick: () => show('sim', 'sim-back'),
        }, phoneIcon()) : null),
      el(doc, 'div', { class: 'cx-msgs', role: 'log', 'aria-live': 'polite' },
        state.older != null ? el(doc, 'button', { type: 'button', class: 'cx-btn', 'data-size': 'sm', 'data-key': 'older', onclick: loadOlder }, text('Ver anteriores', 'See earlier')) : null,
        state.loadingThread
          ? [el(doc, 'p', { class: 'cx-sr', role: 'status' }, text('Carregando mensagens', 'Loading messages')), ...skeletons('div')]
          : state.messages.map(bubble)),
      errorView(),
      approvalNotice(c),
      block ? el(doc, 'p', { class: 'cx-banner', 'data-block': block.code, 'data-tone': block.code === 'agent_mode' ? null : 'risk' }, blockLabel(block)) : null,
      modeButton,
      el(doc, 'form', { class: 'cx-composer', onsubmit: (ev) => { ev.preventDefault(); send(c); } },
        el(doc, 'textarea', { 'aria-label': text('Mensagem', 'Message'), 'data-key': `draft-${c.id}`, disabled: block !== null || state.busy, maxlength: 4096, rows: 1,
          value: state.drafts.get(c.id) ?? '',
          oninput: (ev) => { state.drafts.set(c.id, ev.target.value); syncButton(); } }),
        button));
  }

  function approvalNotice(c) {
    const notice = pendingNotice(c.id, state.proposals, state.stages);
    if (!notice) return null;
    const from = notice.fromKey ? stageName(notice.fromKey, notice.fromName) : '';
    const to = notice.toKey ? stageName(notice.toKey, notice.toName) : '';
    const countLabel = notice.count === 1
      ? text('1 para aprovar', '1 to approve')
      : text(`${notice.count} para aprovar`, `${notice.count} to approve`);
    return el(doc, 'a', { class: 'cx-pending', href: notice.href, 'data-key': 'pending' },
      glyph(['M5 12.5l4.2 4.2L19 7.5'], 'cx-pending-check'),
      el(doc, 'span', { class: 'cx-pending-count' }, countLabel),
      from && to ? el(doc, 'span', { class: 'cx-pending-move' },
        el(doc, 'span', {}, from),
        el(doc, 'span', { 'aria-hidden': 'true' }, '→'),
        el(doc, 'strong', {}, to)) : null,
      el(doc, 'span', { class: 'cx-pending-go' },
        el(doc, 'span', { class: 'cx-pending-go-label' }, text('Aprovações', 'Approvals')),
        glyph(['M9 6l6 6-6 6'], 'cx-pending-chev')));
  }

  function oneTouchLines() {
    const conversation = selectedConversation();
    // An open conversation supplies its own customer lines, and only when the phones match.
    if (conversation) {
      if (!samePhone(conversation.contact?.phone, state.sim.phone)) return [];
      const seen = new Set();
      const lines = [];
      for (const message of state.messages) {
        if (message.direction !== 'in' || message.author !== 'customer') continue;
        const body = String(message.body ?? '').trim();
        if (!body || seen.has(body)) continue;
        seen.add(body);
        lines.push(body);
      }
      return lines;
    }
    // No conversation is open. The desktop simulator still offers the walkthrough on Cliente DEMO.
    if (phoneForApi(state.sim.phone) !== DEMO_PHONE) return [];
    return WALKTHROUGH_LINES.slice();
  }

  function tapsView() {
    const taps = oneTouchLines();
    if (!taps.length) return el(doc, 'div', { 'data-key': 'taps' });
    return el(doc, 'div', { class: 'cx-taps', 'data-key': 'taps' },
      el(doc, 'p', { class: 'cx-taps-title' }, text('Enviar com um toque', 'Send with one tap')),
      ...taps.map((line, index) => el(doc, 'button', {
        type: 'button', class: 'cx-btn cx-tap', 'data-key': `tap-${index}`, disabled: state.busy,
        onclick: () => {
          if (!shortcutAllowed(line)) {
            refreshTaps();
            return undefined;
          }
          return simulate(line, true);
        },
      }, el(doc, 'span', { class: 'cx-tap-text' }, line), glyph(['M4.5 11.5L20 5l-6.2 14-2.2-6.2z'], 'cx-tap-icon'))));
  }

  function refreshTaps() {
    const current = root.querySelector('[data-key="taps"]');
    if (!current) return;
    const next = tapsView();
    current.replaceWith(next);
  }

  function simulatorView() {
    const shownPhone = formatPhone(state.sim.phone);
    const knownDemo = phoneForApi(state.sim.phone) === DEMO_PHONE;
    const button = el(doc, 'button', {
      type: 'submit', class: 'cx-btn', 'data-key': 'sim-send', disabled: state.busy || !state.sim.body.trim(),
    }, text('Enviar como cliente', 'Send as customer'));
    return el(doc, 'aside', { class: 'cx-simulator', 'aria-label': text('Simulador de WhatsApp', 'WhatsApp simulator') },
      el(doc, 'button', { type: 'button', class: 'cx-btn cx-narrow', 'data-size': 'sm', 'data-key': 'sim-back',
        onclick: () => show('list', 'open-sim') }, text('Voltar', 'Back')),
      narrowError('retry-sim'),
      el(doc, 'div', { class: 'cx-phone' },
        el(doc, 'div', { class: 'cx-phone-top' },
          el(doc, 'strong', {}, knownDemo ? DEMO_NAME : text('Telefone do cliente', 'Customer phone')),
          el(doc, 'span', {}, shownPhone),
          el(doc, 'span', { class: 'cx-demo' }, 'DEMO')),
        tapsView(),
        el(doc, 'form', { onsubmit: (ev) => { ev.preventDefault(); return simulate(); } },
          el(doc, 'label', {}, text('Telefone do cliente', 'Customer phone'),
            el(doc, 'input', {
              'data-key': 'sim-phone', inputmode: 'tel', value: shownPhone,
              oninput: (ev) => { state.sim.phone = ev.target.value; refreshTaps(); },
            })),
          el(doc, 'label', {}, text('Mensagem do cliente', 'Customer message'),
            el(doc, 'textarea', {
              'data-key': 'sim-body', maxlength: 4096, value: state.sim.body,
              disabled: state.busy,
              oninput: (ev) => { state.sim.body = ev.target.value; button.disabled = state.busy || !ev.target.value.trim(); },
            })),
          button)));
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
      el(doc, 'div', { class: 'cx-head' }, el(doc, 'h1', {}, text('Conversas', 'Conversations')),
        recordedReplies ? el(doc, 'div', { class: 'cx-notice', 'data-tone': 'warn', role: 'status', 'data-key': 'recorded' }, text('Resposta gravada, sem IA', 'Recorded reply, no AI')) : null),
      el(doc, 'div', { class: 'cx-chat', 'data-sim': simulator, 'data-pane': state.pane, 'data-narrow': state.narrow }, listView(), threadView(), simulator ? simulatorView() : null));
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

  // Only this handler changes the narrow layout, so no control hides before the focus is read,
  // whenever the browser sends the media event.
  function onBreakpoint() {
    const held = doc.activeElement;
    state.narrow = narrow.matches;
    root.querySelector('.cx-chat')?.toggleAttribute('data-narrow', state.narrow);
    if (!root.contains(held) || held.getClientRects().length > 0) return;
    const next = state.narrow
      ? { list: 'search', thread: 'back', sim: 'sim-back' }[state.pane]
      : {
        back: `conv-${state.selected}`, 'sim-back': 'sim-body', 'open-sim': 'sim-body',
        'retry-list': 'retry', 'retry-sim': 'retry',
      }[held.getAttribute('data-key')];
    const target = byKey(next);
    (target?.getClientRects().length > 0 ? target : byKey('search'))?.focus();
  }
  function onLanguage() { render(); }
  narrow.addEventListener('change', onBreakpoint);
  win.addEventListener('crm:languagechange', onLanguage);

  const unsubscribe = api.subscribe?.(refresh);
  render();
  await refresh();
  const destroy = () => {
    narrow.removeEventListener('change', onBreakpoint);
    win.removeEventListener('crm:languagechange', onLanguage);
    unsubscribe?.();
  };
  return { state, refresh, select, render, destroy };
}
