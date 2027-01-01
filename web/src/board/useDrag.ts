import { useEffect, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent, RefObject } from "react";
import type { StageColumn } from "../lib/types";
import { columnFromX, findDeal, slotFromY } from "./logic.js";

export interface Drag { dealId: number; stageId: number; index: number }

/**
 * Mouse and pen dragging with pointer events. Touch is left to scrolling: on phones
 * the "Mover para" menu replaces dragging.
 */
export function useDrag(root: RefObject<HTMLElement | null>, stages: StageColumn[],
                        onDrop: (d: Drag) => void) {
  const [drag, setDrag] = useState<Drag | null>(null);
  const latest = useRef({ stages, onDrop });
  latest.current = { stages, onDrop };
  const stop = useRef<(() => void) | null>(null);
  const dragged = useRef(false);
  useEffect(() => () => stop.current?.(), []);

  function onPointerDown(e: ReactPointerEvent, dealId: number) {
    dragged.current = false;
    if (e.button !== 0 || e.pointerType === "touch") return;
    const start = { x: e.clientX, y: e.clientY };
    let target: Drag | null = null;

    const move = (ev: PointerEvent) => {
      if (!target && Math.hypot(ev.clientX - start.x, ev.clientY - start.y) < 6) return;
      const columns = [...(root.current?.querySelectorAll<HTMLElement>(".cx-col") ?? [])];
      if (!columns.length) return;
      ev.preventDefault();
      dragged.current = true;
      const c = columnFromX(columns.map((n) => n.getBoundingClientRect()), ev.clientX);
      const stage = latest.current.stages.find((s) => s.id === Number(columns[c]!.dataset.stageId));
      if (!stage) return;
      const cards = [...columns[c]!.querySelectorAll<HTMLElement>(".cx-deal")]
        .filter((n) => n.dataset.dealId !== String(dealId));
      const mids = cards.map((n) => { const r = n.getBoundingClientRect(); return r.top + r.height / 2; });
      const slot = slotFromY(mids, ev.clientY);
      const anchor = cards[slot] ?? cards.at(-1);
      const remaining = stage.deals.filter((d) => d.id !== dealId);
      const anchorIndex = remaining.findIndex((d) => String(d.id) === anchor?.dataset.dealId);
      const index = anchorIndex < 0 ? remaining.length : anchorIndex + (slot === cards.length ? 1 : 0);
      target = { dealId, stageId: stage.id, index };
      setDrag(target);
    };
    const finish = (commit: boolean) => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", cancel);
      window.removeEventListener("keydown", key);
      stop.current = null;
      setDrag(null);
      if (commit && target && findDeal(latest.current.stages, dealId)) latest.current.onDrop(target);
    };
    const up = () => finish(true);
    const cancel = () => finish(false);
    const key = (ev: KeyboardEvent) => { if (ev.key === "Escape") finish(false); };

    stop.current?.();
    stop.current = () => finish(false);
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", cancel);
    window.addEventListener("keydown", key);
  }

  /** True once after a drag, so the click that follows it does not open the card. */
  const wasDragged = () => dragged.current;

  return { drag, onPointerDown, wasDragged };
}
