# D2: conversations screen

- Entry: `src/conversations/view.js`, `mountConversations(element, api, { simulator })`. Call `destroy()` on unmount.
- API: `createHttpApi({ csrfToken })` (real) or `createFakeApi()` (demo data).
- Styles: D0 `styles/base.css`, then `conversations/conversations.css`.
- The screen mounts inside the D0 `Shell` through a ref. It renders its own "Conversas" heading, so do not add a `PageHead`; shell and navigation are not part of it.
- Tests: `node --test web/tests/conversations/*.test.mjs` (Node is not installed on this server).
- Narrow screens (760 px and less) show list, thread or simulator, one at a time.
- A contact without name shows the phone, else "Sem nome".
- The simulator starts on Cliente DEMO, `+5553999990000` from `demo/seed/seed.py`, shown as `+55 53 99999-0000`. The request still sends the compact number.
- One tap repeats a customer line already loaded for the open conversation, exactly as the API returned it, and only when that contact's phone is the simulator destination. While no conversation is open and the destination is still Cliente DEMO, the shortcuts are the three README walkthrough lines: `Qual é a garantia dos painéis?`, `Pode mandar a proposta, minha conta é 600 reais.` and `quero falar com um atendente`. Editing the number or opening another conversation removes those shortcuts. Free typing still sends to the number in the field. The screen stores no other sample sentences. A send already in progress ignores a second tap.
- A source shows the document name. Enter or a tap sets `aria-expanded` and reveals the literal quote, not the answer.
- Labels follow `web/src/lib/i18n.js` (`text`, `getLanguage`) and `crm:languagechange` without dropping the draft, the focus, or the open conversation. "Resposta gravada, sem IA" stays in those words.
- Browser checks: serve `web/` and open `tests/conversations/screens.html` and `tests/conversations/focus.html`; `shell.html` checks the phone layout with the app menu.
- When `GET /api/session` has `recorded_replies: true`, a fixed warning "Resposta gravada, sem IA" shows.
- Browser check for mounting and that warning: `tests/conversations/mount.html`.
