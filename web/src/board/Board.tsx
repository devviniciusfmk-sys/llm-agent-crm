import { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import type { KeyboardEvent, PointerEvent as ReactPointerEvent, ReactNode } from "react";
import { Badge, Button, DealCard, Notice, PageHead, Skeleton } from "../components";
import { money, STAGE_PT } from "../lib/format";
import { getLanguage, stageName, text } from "../lib/i18n.js";
import type { Deal, StageColumn } from "../lib/types";
import type { BoardApi } from "./api";
import { applyMove, dealsIn, idle, keyboard, shownDeals, stageAge, stagesForFilter, type BoardFilter } from "./logic.js";
import { MoveMenu } from "./MoveMenu";
import { createBoardStore } from "./store.js";
import { useDrag } from "./useDrag";
import "./board.css";

const STAGE_KEYS = ["new", "qualifying", "proposal", "negotiation", "won", "lost"] as const;
const WIDE_LIMIT = 5;
const NARROW_LIMIT = 4;

function namesByKey(): Record<string, string> {
  const names: Record<string, string> = {};
  for (const key of STAGE_KEYS) names[key] = stageName(key, STAGE_PT[key] ?? key);
  return names;
}

function moreLabel(hidden: number): string {
  if (hidden === 1) return text("Ver mais 1 negócio", "Show 1 more deal");
  return text(`Ver mais ${hidden} negócios`, `Show ${hidden} more deals`);
}

function stageFill(key: string): number {
  if (key === "qualifying") return 0.25;
  if (key === "proposal") return 0.5;
  if (key === "negotiation") return 0.75;
  if (key === "won") return 1;
  return 0;
}

function pie(fraction: number): string {
  if (fraction >= 0.75) return "M12 12L12 5A7 7 0 0 1 19 12A7 7 0 0 1 12 19A7 7 0 0 1 5 12Z";
  if (fraction >= 0.5) return "M12 12L12 5A7 7 0 0 1 19 12A7 7 0 0 1 12 19Z";
  return "M12 12L12 5A7 7 0 0 1 19 12Z";
}

function StageMark({ stageKey }: { stageKey: string }) {
  const fill = stageFill(stageKey);
  return (
    <svg className="cx-stage-mark" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="12" cy="12" r="7" />
      {fill === 1 && <circle cx="12" cy="12" r="7" fill="currentColor" stroke="none" />}
      {fill > 0 && fill < 1 && <path d={pie(fill)} fill="currentColor" stroke="none" />}
      {stageKey === "lost" && <path d="M9 9l6 6" />}
    </svg>
  );
}

const OPEN_FILTER: { id: BoardFilter; pt: string; en: string } = { id: "open", pt: "Em aberto", en: "Open" };
const FILTERS: { id: BoardFilter; pt: string; en: string }[] = [
  OPEN_FILTER,
  { id: "won", pt: "Ganho", en: "Won" },
  { id: "lost", pt: "Perdido", en: "Lost" },
];

function BoardFilters({ narrow, filter, stages, onChoose }: {
  narrow: boolean;
  filter: BoardFilter;
  stages: StageColumn[];
  onChoose: (next: BoardFilter) => void;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const count = (id: BoardFilter) => dealsIn(stagesForFilter(stages, id));
  useEffect(() => {
    if (!open) return;
    const close = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setOpen(false);
      box.current?.querySelector<HTMLButtonElement>(".cx-filter")?.focus();
    };
    window.addEventListener("pointerdown", close);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("pointerdown", close);
      window.removeEventListener("keydown", onKey);
    };
  }, [open]);
  if (!narrow) {
    return (
      <div className="cx-filters" role="group" aria-label={text("Filtro do quadro", "Board filter")}>
        {FILTERS.map((item) => (
          <button key={item.id} type="button" className="cx-filter" aria-pressed={filter === item.id} onClick={() => onChoose(item.id)}>
            {text(item.pt, item.en)} <span className="cx-filter-n">{count(item.id)}</span>
          </button>
        ))}
      </div>
    );
  }
  const current = FILTERS.find((item) => item.id === filter) ?? OPEN_FILTER;
  return (
    <div className="cx-filter-one" ref={box}>
      <button
        type="button"
        className="cx-filter"
        aria-expanded={open}
        aria-haspopup="menu"
        onClick={() => setOpen((value) => !value)}
      >
        <span>{text(current.pt, current.en)}</span>
        <span className="cx-filter-n">{count(current.id)}</span>
        <span aria-hidden="true">▾</span>
      </button>
      {open && (
        <div className="cx-menu cx-filter-menu" role="menu" aria-label={text("Filtro do quadro", "Board filter")}>
          {FILTERS.map((item) => (
            <button
              key={item.id}
              type="button"
              role="menuitemradio"
              aria-checked={filter === item.id}
              onClick={() => { onChoose(item.id); setOpen(false); }}
            >
              {text(item.pt, item.en)} <span className="cx-filter-n">{count(item.id)}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export function Board({ api, onOpenDeal }: { api: BoardApi; onOpenDeal?: (d: Deal) => void }) {
  const store = useMemo(() => createBoardStore(api, { stageNames: namesByKey() }), [api]);
  const state = useSyncExternalStore(store.subscribe, store.getState);
  const [lift, setLift] = useState(idle);
  const [filter, setFilter] = useState<BoardFilter>("open");
  const [cursor, setCursor] = useState(0);
  const [expanded, setExpanded] = useState<ReadonlySet<number>>(() => new Set());
  const [narrow, setNarrow] = useState(() => typeof matchMedia === "function" && matchMedia("(max-width: 760px)").matches);
  const [language, setLanguage] = useState(getLanguage);
  const root = useRef<HTMLDivElement>(null);
  const refocus = useRef<number | null>(null);
  const { drag, onPointerDown, wasDragged } = useDrag(root, state.stages,
    (d) => void store.move(d.dealId, d.stageId, d.index));

  useEffect(() => {
    void store.refresh();
    return api.subscribe(() => void store.refresh());
  }, [api, store]);

  useEffect(() => {
    const onLanguage = () => {
      setLanguage(getLanguage());
      store.applyNames(namesByKey());
    };
    window.addEventListener("crm:languagechange", onLanguage);
    return () => window.removeEventListener("crm:languagechange", onLanguage);
  }, [store]);

  useEffect(() => {
    const query = matchMedia("(max-width: 760px)");
    const apply = () => setNarrow(query.matches);
    apply();
    query.addEventListener("change", apply);
    return () => query.removeEventListener("change", apply);
  }, []);

  // A card that changes column is a new DOM node: give the focus back to it.
  useLayoutEffect(() => {
    if (refocus.current === null) return;
    const card = root.current?.querySelector<HTMLElement>(`[data-deal-id="${refocus.current}"]`);
    // Only when the focus was lost, never pulling it from where the user went.
    if (document.activeElement === document.body || !document.activeElement) card?.focus();
    if (lift.mode === "idle" && !state.pending.has(refocus.current)) refocus.current = null;
  });

  // A click anywhere puts a lifted card back.
  useEffect(() => {
    if (lift.mode !== "lifted") return;
    const cancel = () => setLift(idle);
    window.addEventListener("pointerdown", cancel);
    return () => window.removeEventListener("pointerdown", cancel);
  }, [lift.mode]);

  // While a card is lifted or dragged, the board shows where it would land.
  const preview = drag ?? (lift.mode === "lifted" ? lift : null);
  const shown = preview ? applyMove(state.stages, preview.dealId, preview.stageId, preview.index) : state.stages;
  const names = new Map(state.users.map((u) => [u.id, u.name]));
  const filtered = stagesForFilter(shown, filter);
  const at = filtered.length === 0 ? 0 : Math.min(cursor, filtered.length - 1);
  const columns = narrow ? filtered.slice(at, at + 1) : filtered;
  const limit = narrow ? NARROW_LIMIT : WIDE_LIMIT;

  function chooseFilter(next: BoardFilter) {
    setFilter(next);
    setCursor(0);
    setExpanded(new Set());
  }

  function onKeyDown(e: KeyboardEvent, dealId: number) {
    if (e.target !== e.currentTarget) return;
    if (lift.mode === "idle" && e.key === "Enter") {
      const deal = state.stages.flatMap((s) => s.deals).find((d) => d.id === dealId);
      if (deal) onOpenDeal?.(deal);
      return;
    }
    if (lift.mode === "idle" && state.pending.has(dealId)) return;
    if (lift.mode === "lifted" && lift.dealId !== dealId) return;
    const r = keyboard(lift, e.key, state.stages, dealId);
    if (r.state === lift && !r.action) return;
    if (e.key !== "Tab") e.preventDefault(); // Tab cancels and still moves the focus
    refocus.current = e.key === "Tab" ? null : dealId;
    setLift(r.state);
    if (r.say) store.say(r.say);
    if (r.action?.type === "drop") void store.move(r.action.dealId, r.action.stageId, r.action.index);
  }

  function moveFromMenu(deal: Deal, stageId: number) {
    setLift(idle);
    refocus.current = deal.id;
    void store.move(deal.id, stageId, 0);
  }

  const pageHead = (actions?: ReactNode) => (
    <PageHead
      title={text("Quadro", "Board")}
      sub={narrow ? undefined : text(
        "Use o menu Mover para. No computador, também dá para arrastar ou usar espaço e setas.",
        "Use the Move to menu. On a computer, you can also drag or use space and the arrow keys.",
      )}
      actions={actions}
    />
  );

  if (state.status === "loading") {
    return <>{pageHead()}<div className="cx-board" aria-busy="true" data-lang={language}>{[0, 1, 2].map((i) => (
      <div className="cx-col" key={i}>
        <div className="cx-skel-head" aria-hidden="true"><Skeleton /></div>
        <Skeleton label={text("Carregando o quadro", "Loading the board")} /><Skeleton />
      </div>
    ))}</div></>;
  }
  if (state.status === "signed-out") {
    return <>{pageHead()}<Notice tone="warn" action={<a className="cx-btn" href="/entrar">Entrar</a>}>{text("Entre para ver o quadro.", "Sign in to see the board.")}</Notice></>;
  }
  if (state.status === "error") {
    return <>{pageHead()}<Notice tone="risk" action={<Button onClick={() => void store.retry()}>{text("Tentar de novo", "Try again")}</Button>}>
      {text("Não foi possível carregar o quadro.", "The board could not be loaded.")}</Notice></>;
  }

  return (
    <>
      {pageHead(<BoardFilters narrow={narrow} filter={filter} stages={state.stages} onChoose={chooseFilter} />)}
      <div className="cx-board-notes">
        {state.alert && <Notice tone="risk">{state.alert}</Notice>}
        {!state.stages.some((s) => s.deals.length) && (
          <Notice>{text(
            "Nenhum negócio ainda. Quando chegar uma conversa, o cartão aparece aqui.",
            "No deals yet. When a conversation arrives, the card shows up here.",
          )}</Notice>
        )}
        {narrow && (
          <p className="cx-touch-hint">{text(
            "No toque, use o menu Mover para.",
            "On touch, use the Move to menu.",
          )}</p>
        )}
        {/* Sighted keyboard users. Screen readers already get state.announce. */}
        {lift.mode === "lifted" && (
          <div className="cx-notice" aria-hidden="true">
            {text(
              "Cartão levantado: setas movem, Espaço ou Enter solta, Esc cancela.",
              "Card lifted: arrow keys move it, Space or Enter drops it, Esc cancels.",
            )}
          </div>
        )}
      </div>
      <div className="cx-board" ref={root} data-lang={language}>
        {columns.map((stage) => (
          <StageColumnView
            key={stage.id}
            stage={stage}
            narrow={narrow}
            position={at + 1}
            total={filtered.length}
            onPrev={() => setCursor(Math.max(0, at - 1))}
            onNext={() => setCursor(Math.min(filtered.length - 1, at + 1))}
            deals={shownDeals(stage.deals, limit, expanded.has(stage.id))}
            onReveal={() => setExpanded((current) => new Set(current).add(stage.id))}
            names={names}
            previewId={preview?.dealId}
            pending={state.pending}
            targets={state.stages}
            onKeyDown={onKeyDown}
            onPointerDown={onPointerDown}
            wasDragged={wasDragged}
            onOpenDeal={onOpenDeal}
            onMove={moveFromMenu}
            onMenu={() => setLift(idle)}
          />
        ))}
      </div>
      <div className="cx-sr" role="status" aria-live="polite">{state.announce}</div>
    </>
  );
}

function StageColumnView({ stage, narrow, position, total, onPrev, onNext, deals, onReveal, names, previewId, pending, targets, onKeyDown, onPointerDown, wasDragged, onOpenDeal, onMove, onMenu }: {
  stage: StageColumn;
  narrow: boolean;
  position: number;
  total: number;
  onPrev: () => void;
  onNext: () => void;
  deals: { deals: Deal[]; hidden: number };
  onReveal: () => void;
  names: Map<number, string>;
  previewId?: number;
  pending: Set<number>;
  targets: StageColumn[];
  onKeyDown: (e: KeyboardEvent, dealId: number) => void;
  onPointerDown: (e: ReactPointerEvent<HTMLElement>, dealId: number) => void;
  wasDragged: () => boolean;
  onOpenDeal?: (d: Deal) => void;
  onMove: (deal: Deal, stageId: number) => void;
  onMenu: () => void;
}) {
  const title = stageName(stage.key, stage.name);
  return (
    <section className="cx-col" data-kind={stage.kind} data-stage={stage.key} aria-labelledby={`st-${stage.id}`}>
      <header className={narrow ? "cx-col-head-narrow" : undefined}>
        {narrow && (
          <button type="button" className="cx-stage-nav" aria-label={text("Etapa anterior", "Previous stage")} disabled={position <= 1} onClick={onPrev}>‹</button>
        )}
        <div className="cx-stage-title">
          <StageMark stageKey={stage.key} />
          <h2 id={`st-${stage.id}`}>
            {title} <Badge>{stage.deals.length}</Badge>
          </h2>
          <span className="cx-col-total cx-num">
            {money(stage.total_cents)}
            {narrow && total > 0 && (
              <span className="cx-stage-pos">{text(`${position} de ${total}`, `${position} of ${total}`)}</span>
            )}
          </span>
        </div>
        {narrow && (
          <button type="button" className="cx-stage-nav" aria-label={text("Próxima etapa", "Next stage")} disabled={position >= total} onClick={onNext}>›</button>
        )}
      </header>
      <ol>
        {stage.deals.length === 0 && <li className="cx-empty">{text("Nenhum negócio aqui", "No deals here")}</li>}
        {deals.deals.map((deal) => (
          <DealCard
            key={deal.id}
            deal={deal}
            ownerName={deal.owner_id === null ? undefined : names.get(deal.owner_id)}
            dragging={previewId === deal.id}
            age={stageAge(deal.stage_entered_at)}
            data-deal-id={deal.id}
            data-busy={pending.has(deal.id) ? "" : undefined}
            aria-busy={pending.has(deal.id)}
            aria-keyshortcuts="Space Enter"
            onKeyDown={(e: KeyboardEvent) => onKeyDown(e, deal.id)}
            onPointerDown={(e: ReactPointerEvent<HTMLElement>) => {
              if (!pending.has(deal.id)) onPointerDown(e, deal.id);
            }}
            onClick={() => { if (!wasDragged()) onOpenDeal?.(deal); }}
            moveControl={(
              <MoveMenu
                deal={deal}
                stages={targets}
                onMove={onMove}
                onInteract={onMenu}
              />
            )}
          />
        ))}
      </ol>
      {deals.hidden > 0 && (
        <button type="button" className="cx-more" onClick={onReveal}>{moreLabel(deals.hidden)}</button>
      )}
    </section>
  );
}
