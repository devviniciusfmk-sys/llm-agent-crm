# D3: ficha, aprovações, painel e login

- Screens (D1 convention): `src/screens/{deal,approvals,panel,login}.tsx` on `/ficha?id=`, `/aprovacoes`, `/painel`, `/entrar`.
  `conversations.tsx` mounts the D2 screen on `/conversas`.
- The screens are plain DOM views in `src/d3/`, tested in a browser without a build. The `.tsx` files only mount them.
- `VITE_FAKE_API=1` uses `src/d3/fake.js` (DEMO; `ana@soldopampa.demo`, any non-empty password).
- Tests: `node --test web/tests/d3/*.test.mjs` (Node is not installed on this server). Not compiled.

For the integrator
- The router (`main.tsx`) and toolchain come from D1; this branch does not have them until D1 is merged.
- `app/main.py` serves `index.html` only at `/`: every path above needs the SPA fallback, query string kept.
- The D1 board does not open the card yet: `<Board onOpenDeal={(d) => location.assign(`/ficha?id=${d.id}`)} />`.
- `Shell` has no links to `/painel`, `/ficha` or `/entrar`. The navigation needs them as direct `<a>` children of
  `extra` (Painel, Ficha, Entrar), with `aria-current="page"` on the open one (`current` only knows
  board, chats and approvals). Up to 760 px the bar is a 3-column grid, so six links make two rows.
