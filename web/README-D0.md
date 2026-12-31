# web/ · D0 visual base (v1.1)

Design from the Astra previews: paper `#F2F5F4`, ink `#112D30`, bar `#103536`, action `#006858`, amber `#744500` on `#FFF0C8`. Inter 400–700 from `web/public/fonts` (OFL and Apache-2.0). No UI library.

- `src/styles/tokens.css`: colours, spacing, fonts. Use variables only.
- `src/styles/base.css`: all component classes (`cx-*`). Import once in `main.tsx`. 360 px layout included (bottom nav, 84vw columns).
- `src/lib/types.ts`: types copied from `contracts/openapi.yaml`. `format.ts`: money, dates, pt-BR stage names.
- `src/components/index.tsx`: Shell, PageHead, Button, Badge, Avatar, Money, DealCard, Column, Bubble, Proof, ProposalCard.
- `design/preview.html`: open in a browser, no build. Hash `#board`, `#chats`, `#approvals`, `#states` pick the screen. All data is DEMO.

Hooks for others
- D1: `Column renderDeal={(d)=> <Sortable><DealCard .../></Sortable>}`; DealCard takes `dragging` and spreads extra props (`ref`, listeners) onto the `<li>`. Pass the move menu as `moveControl`. `stages` and `onMove` are ignored and are not a second control.
- D2: `Bubble`, `.cx-chat`, `.cx-list`, `.cx-thread`, `.cx-composer`, `.cx-banner`.
- States: `Skeleton`, `Notice`, `Bubble` (`failed`, source seal with `aria-expanded`), `ProposalCard` (`onUndo`). The bar is Quadro, Conversas and Aprovações. Painel and Sair are in the account menu. Entrar shows only when signed out. `Shell extra` renders inside that menu.
- D3: `ProposalCard`, `Proof`, `.cx-queue`; panel/login reuse tokens and `.cx-btn`.

Not done in D0: Vite/package.json and a type-check (no node on the server, disk under the 12 GiB reserve). The integrator or D1 owns the toolchain.
Rules: touch targets 44 px, focus ring on all controls, colour is never the only signal (badges carry text).
