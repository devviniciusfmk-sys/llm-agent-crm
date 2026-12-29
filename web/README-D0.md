# web/ · D0 visual base (v1.1)

Design "Pampa": warm paper, pine green, saffron for the agent, clay for risk. No UI library.

- `src/styles/tokens.css`: colours, spacing, fonts. Use variables only.
- `src/styles/base.css`: all component classes (`cx-*`). Import once in `main.tsx`. 360 px layout included (bottom nav, 84vw columns).
- `src/lib/types.ts`: types copied from `contracts/openapi.yaml`. `format.ts`: money, dates, pt-BR stage names.
- `src/components/index.tsx`: Shell, PageHead, Button, Badge, Avatar, Money, DealCard, Column, Bubble, Proof, ProposalCard.
- `design/preview.html`: open in a browser, no build. Hash `#board`, `#chats`, `#approvals`, `#states` pick the screen. All data is DEMO.

Hooks for others
- D1: `Column renderDeal={(d)=> <Sortable><DealCard .../></Sortable>}`; DealCard takes `dragging` and spreads extra props (`ref`, listeners) onto the `<li>`.
- D2: `Bubble`, `.cx-chat`, `.cx-list`, `.cx-thread`, `.cx-composer`, `.cx-banner`.
- States: `Skeleton`, `Notice`, `Bubble` (`failed`), `ProposalCard` (`onUndo`). `DealCard` shows "Mover para" when given `stages` and `onMove`. `Shell extra` takes the D3 links.
- D3: `ProposalCard`, `Proof`, `.cx-queue`; panel/login reuse tokens and `.cx-btn`.

Not done in D0: Vite/package.json and a type-check (no node on the server, disk under the 12 GiB reserve). The integrator or D1 owns the toolchain.
Rules: touch targets 44 px, focus ring on all controls, colour is never the only signal (badges carry text).
