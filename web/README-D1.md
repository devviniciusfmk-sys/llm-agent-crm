# web/ · D1: board and toolchain

**Not compiled yet:** the server has no Node. No install, type-check or build has run.

- `npm install`, then `npm run dev` (proxy to the API on :8000) or `npm run build` (output in `web/dist`).
- `VITE_FAKE_API=1 npm run dev` shows the board on DEMO data.
- The lock file does not exist yet: create it on the first install.
- Screens: add `src/screens/<name>.tsx` exporting `route = { path, current? }` and a default component.
  `app/main.py` serves `index.html` only at `/`: other paths need an SPA fallback (integrator).
- Board: `src/board/`. `logic.js`, `store.js`, `api.js`, `fake.js` are plain ES modules with `.d.ts` files,
  so they are tested in a browser without a build: `pytest tests/web`.
- Stage names on screen come from `stage.key` (`STAGE_PT`); the API names are in English. Cards show time in stage.
- Keyboard: Space lifts, arrows move, Space or Enter drops, Esc or Tab cancels. Enter opens the card
  (`Board onOpenDeal`, for D3).
- Touch does not drag (it scrolls); the "Mover para" menu replaces dragging.
