# D2: conversations screen

- Entry: `src/conversations/view.js`, `mountConversations(element, api, { simulator })`. Call `destroy()` on unmount.
- API: `createHttpApi({ csrfToken })` (real) or `createFakeApi()` (demo data).
- Styles: D0 `styles/base.css`, then `conversations/conversations.css`.
- The screen mounts inside the D0 `Shell` through a ref. It renders its own "Conversas" heading, so do not add a `PageHead`; shell and navigation are not part of it.
- Tests: `node --test web/tests/conversations/*.test.mjs` (Node is not installed on this server).
- Narrow screens (760 px and less) show list, thread or simulator, one at a time.
- A contact without name shows the phone, else "Sem nome".
- Browser checks: serve `web/` and open `tests/conversations/screens.html` and `tests/conversations/focus.html`; `shell.html` checks the phone layout with the app menu.
- When `GET /api/session` has `recorded_replies: true`, a fixed warning "Resposta gravada, sem IA" shows.
- Browser check for mounting and that warning: `tests/conversations/mount.html`.
