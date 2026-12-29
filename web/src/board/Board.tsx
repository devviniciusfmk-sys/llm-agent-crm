import { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import type { KeyboardEvent } from "react";
import { Button, Column, DealCard, Notice, PageHead, Skeleton } from "../components";
import { STAGE_PT } from "../lib/format";
import type { Deal } from "../lib/types";
import type { BoardApi } from "./api";
import { applyMove, idle, keyboard, stageAge } from "./logic.js";
import { createBoardStore } from "./store.js";
import { useDrag } from "./useDrag";
import "./board.css";

export function Board({ api, onOpenDeal }: { api: BoardApi; onOpenDeal?: (d: Deal) => void }) {
  const store = useMemo(() => createBoardStore(api, { stageNames: STAGE_PT }), [api]);
  const state = useSyncExternalStore(store.subscribe, store.getState);
  const [lift, setLift] = useState(idle);
  const root = useRef<HTMLDivElement>(null);
  const refocus = useRef<number | null>(null);
  const { drag, onPointerDown, wasDragged } = useDrag(root, state.stages,
    (d) => void store.move(d.dealId, d.stageId, d.index));

  useEffect(() => {
    void store.refresh();
    return api.subscribe(() => void store.refresh());
  }, [api, store]);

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
  const targets = state.stages.map((s) => ({ id: s.id, name: s.name }));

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

  const head = <PageHead title="Quadro" sub="Use o menu Mover para. No computador, também dá para arrastar ou usar espaço e setas." />;

  if (state.status === "loading") {
    return <>{head}<div className="cx-board" aria-busy="true">{[0, 1, 2].map((i) => (
      <div className="cx-col" key={i}>
        <div className="cx-skel-head" aria-hidden="true"><Skeleton /></div>
        <Skeleton label="Carregando o quadro" /><Skeleton />
      </div>
    ))}</div></>;
  }
  if (state.status === "signed-out") {
    return <>{head}<Notice tone="warn" action={<a className="cx-btn" href="/entrar">Entrar</a>}>Entre para ver o quadro.</Notice></>;
  }
  if (state.status === "error") {
    return <>{head}<Notice tone="risk" action={<Button onClick={() => void store.retry()}>Tentar de novo</Button>}>
      Não foi possível carregar o quadro.</Notice></>;
  }

  return (
    <>
      {head}
      <div className="cx-board-notes">
        {state.alert && <Notice tone="risk">{state.alert}</Notice>}
        {!state.stages.some((s) => s.deals.length) && (
          <Notice>Nenhum negócio ainda. Quando chegar uma conversa, o cartão aparece aqui.</Notice>
        )}
        {/* Sighted keyboard users. Screen readers already get state.announce. */}
        {lift.mode === "lifted" && (
          <div className="cx-notice" aria-hidden="true">
            Cartão levantado: setas movem, Espaço ou Enter solta, Esc cancela.
          </div>
        )}
      </div>
      <div className="cx-board" ref={root}>
        {shown.map((stage) => (
          <Column key={stage.id} stage={stage} renderDeal={(deal) => (
            <DealCard key={deal.id} deal={deal}
              ownerName={deal.owner_id === null ? undefined : names.get(deal.owner_id)}
              dragging={preview?.dealId === deal.id}
              age={stageAge(deal.stage_entered_at)}
              data-deal-id={deal.id}
              data-busy={state.pending.has(deal.id) ? "" : undefined}
              aria-busy={state.pending.has(deal.id)}
              aria-keyshortcuts="Space Enter"
              onKeyDown={(e: KeyboardEvent) => onKeyDown(e, deal.id)}
              onPointerDown={(e: Parameters<typeof onPointerDown>[0]) => {
                if (!state.pending.has(deal.id)) onPointerDown(e, deal.id);
              }}
              onClick={() => { if (!wasDragged()) onOpenDeal?.(deal); }}
              stages={targets}
              onMove={(d: Deal, stageId: number) => {
                refocus.current = d.id;
                void store.move(d.id, stageId, 0);
              }} />
          )} />
        ))}
      </div>
      <div className="cx-sr" role="status" aria-live="polite">{state.announce}</div>
    </>
  );
}
