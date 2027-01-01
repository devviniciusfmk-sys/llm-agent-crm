import { useEffect, useRef, useState, type ReactNode } from "react";
import { appUrl } from "../nav.js";
import type { Deal } from "../lib/types";
import { DealDetails } from "./DealDetails";

// Keep the board mounted so that closing a deal restores its filters and scroll position.
export function DealWorkspace({ children, initialDeal }: { initialDeal?: number; children: (open: (deal: Deal) => void, id?: number) => ReactNode }) {
  const [id, setId] = useState<number | undefined>(initialDeal);
  const [full, setFull] = useState(false);
  const pane = useRef<HTMLElement>(null);
  const trigger = useRef<HTMLElement | null>(null);

  function open(deal: Deal) {
    trigger.current = document.querySelector<HTMLElement>(`[data-deal-id="${deal.id}"]`) ?? document.activeElement as HTMLElement;
    setId(deal.id);
  }
  function expand() {
    history.pushState({ ...history.state, expandedDeal: id }, "", appUrl(`/deal?id=${id}`));
    setFull(true);
  }
  useEffect(() => {
    const sync = () => {
      const expanded = history.state?.expandedDeal;
      setFull(typeof expanded === "number");
      if (typeof expanded === "number") setId(expanded);
    };
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, []);
  function close() {
    if (full && history.state?.expandedDeal === id) history.back();
    setId(undefined);
    setFull(false);
    requestAnimationFrame(() => trigger.current?.focus());
  }
  useEffect(() => {
    if (id === undefined || !pane.current) return;
    pane.current.scrollTop = 0;
    if (trigger.current) pane.current.focus({ preventScroll: true });
  }, [id]);
  return <div className="deal-workspace" data-open={id !== undefined} data-full={full}>
    <div className="deal-board">{children(open, id)}</div>
    {id !== undefined && <aside className="deal-drawer" aria-label="Deal details" tabIndex={-1} ref={pane}
      onKeyDown={e => { if (e.key === "Escape") { e.preventDefault(); close(); } }}>
      <DealDetails key={id} id={id} guided={id === initialDeal} close={close} expand={full ? undefined : expand} />
    </aside>}
  </div>;
}
