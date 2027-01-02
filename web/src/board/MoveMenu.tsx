import { useLayoutEffect, useRef, useState } from "react";
import type { KeyboardEvent as ReactKeyboardEvent, PointerEvent as ReactPointerEvent } from "react";
import { stageName } from "../lib/i18n.js";
import type { Deal } from "../lib/types";

export function MoveMenu({ deal, stages, onMove, onInteract }: {
  deal: Deal;
  stages: { id: number; key: string; name: string }[];
  onMove: (deal: Deal, stageId: number) => void;
  onInteract?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLUListElement>(null);
  const label = "Move to";
  const who = deal.contact.name;

  useLayoutEffect(() => {
    if (!open) return;
    const list = menu.current!;
    const anchor = button.current!;
    list.showPopover();
    function position() {
      const rect = anchor.getBoundingClientRect();
      const width = list.offsetWidth;
      const height = list.offsetHeight;
      list.style.left = `${Math.max(8, Math.min(rect.right - width, innerWidth - width - 8))}px`;
      const top = rect.bottom + height + 4 < innerHeight ? rect.bottom + 4 : rect.top - height - 4;
      list.style.top = `${Math.max(8, Math.min(top, innerHeight - height - 8))}px`;
    }
    position();
    list.querySelector<HTMLButtonElement>('[role="menuitem"]')?.focus({ preventScroll: true });
    const outside = (event: PointerEvent) => {
      if (!box.current?.contains(event.target as Node)) setOpen(false);
    };
    window.addEventListener("pointerdown", outside);
    window.addEventListener("resize", position);
    window.addEventListener("scroll", position, true);
    return () => {
      if (list.matches(":popover-open")) list.hidePopover();
      window.removeEventListener("pointerdown", outside);
      window.removeEventListener("resize", position);
      window.removeEventListener("scroll", position, true);
    };
  }, [open]);

  function closeToButton() {
    setOpen(false);
    button.current?.focus();
  }

  function choose(stageId: number) {
    setOpen(false);
    onMove(deal, stageId);
  }

  function onButtonKey(e: ReactKeyboardEvent<HTMLButtonElement>) {
    onInteract?.();
    if (e.key === "Escape" && open) {
      e.preventDefault();
      e.stopPropagation();
      closeToButton();
      return;
    }
    if (e.key === "ArrowDown" || e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      e.stopPropagation();
      setOpen(true);
    }
  }

  function onItemKey(e: ReactKeyboardEvent<HTMLButtonElement>, stageId: number) {
    onInteract?.();
    const items = [...(menu.current?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]') ?? [])];
    const index = items.indexOf(e.currentTarget);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : -1;
      items[(index + step + items.length) % items.length]?.focus();
      return;
    }
    if (e.key === "Escape") {
      e.preventDefault();
      closeToButton();
      return;
    }
    if (e.key === "Tab") {
      setOpen(false);
      return;
    }
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      choose(stageId);
    }
  }

  function stop(e: ReactPointerEvent | ReactKeyboardEvent) {
    e.stopPropagation();
    onInteract?.();
  }

  return (
    <div
      className="cx-move-menu"
      ref={box}
      onClick={(e) => e.stopPropagation()}
      onPointerDown={stop}
      onKeyDown={stop}
    >
      <button
        type="button"
        className="cx-move-btn"
        ref={button}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? `move-${deal.id}` : undefined}
        aria-label={`Move to, ${who}`}
        onClick={() => {
          setOpen((value) => !value);
        }}
        onKeyDown={onButtonKey}
      >
        <span className="cx-move-label" aria-hidden="true">{label}</span>
        <span className="cx-move-dots" aria-hidden="true">···</span>
      </button>
      {open && <div className="cx-dismiss-menu" aria-hidden="true" onClick={() => setOpen(false)} />}
      {open && (
        <ul popover="manual" className="cx-move-pop" id={`move-${deal.id}`} role="menu" ref={menu} aria-label={label}>
          {stages.map((stage) => (
            <li key={stage.id} role="none">
              <button
                type="button"
                className="cx-move-item"
                role="menuitem"
                aria-current={stage.id === deal.stage_id ? "true" : undefined}
                onKeyDown={(e) => onItemKey(e, stage.id)}
                onClick={() => choose(stage.id)}
              >
                {stageName(stage.key, stage.name)}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
