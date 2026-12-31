import { useLayoutEffect, useRef, useState } from "react";
import type { KeyboardEvent as ReactKeyboardEvent, PointerEvent as ReactPointerEvent } from "react";
import { stageName, text } from "../lib/i18n.js";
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
  const fromKey = useRef(false);
  const label = text("Mover para", "Move to");
  const who = deal.contact.name;

  useLayoutEffect(() => {
    if (!open) return;
    menu.current?.querySelector<HTMLButtonElement>('[role="menuitem"]')?.focus();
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
      fromKey.current = true;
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
        aria-label={text(`Mover para, ${who}`, `Move to, ${who}`)}
        onClick={() => {
          if (fromKey.current) { fromKey.current = false; return; }
          setOpen((value) => !value);
        }}
        onKeyDown={onButtonKey}
      >
        <span className="cx-move-label" aria-hidden="true">{label}</span>
        <span className="cx-move-dots" aria-hidden="true">···</span>
      </button>
      {open && (
        <ul className="cx-move-pop" id={`move-${deal.id}`} role="menu" ref={menu} aria-label={label}>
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
