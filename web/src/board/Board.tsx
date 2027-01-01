import { crmHref } from "../nav.js";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import type { KeyboardEvent, PointerEvent as ReactPointerEvent, ReactNode } from "react";
import { Badge, Button, Notice, Skeleton } from "../components";
import { Avatar, Icon } from "../components/identity";
import type { BoardApi } from "./api";
import { applyMove, dealsIn, filterStages, idle, keyboard, stagesForFilter } from "./logic.js";
import { money, timeShort } from "../lib/format";
import { dateTime } from "../lib/display-format.js";
import { stageName } from "../lib/i18n.js";
import type { Conversation, Deal, StageColumn } from "../lib/types";
import { NewDeal } from "../deals/NewDeal";
import { MoveMenu } from "./MoveMenu";
import { createBoardStore } from "./store.js";
import { useDrag } from "./useDrag";
import "./board.css";

const STAGE_KEYS = ["new", "qualifying", "proposal", "negotiation", "won", "lost"] as const;
const ZONE = "America/Chicago";

function namesByKey(): Record<string, string> {
  const names: Record<string, string> = {};
  for (const key of STAGE_KEYS) names[key] = stageName(key, key);
  return names;
}

const calendar = new Intl.DateTimeFormat("en-US", {
  timeZone: ZONE, year: "numeric", month: "numeric", day: "numeric",
});

function civilDay(ms: number) {
  const fields = Object.fromEntries(calendar.formatToParts(ms).map(part => [part.type, part.value]));
  return Date.UTC(Number(fields.year), Number(fields.month) - 1, Number(fields.day)) / 86400000;
}

function ageLabel(iso: string, now: number, narrow: boolean): string {
  const at = Date.parse(iso);
  if (Number.isNaN(at) || at > now) return "";
  const days = civilDay(now) - civilDay(at);
  if (days === 0) return narrow ? "Today in stage" : "Today";
  return narrow ? `${days}d in stage` : `${days}d`;
}

function taskLabel(iso: string | null, now: number): { late: boolean; text: string } | null {
  if (!iso) return null;
  const at = Date.parse(iso);
  if (Number.isNaN(at)) return null;
  const late = at < now;
  const clock = timeShort(iso);
  const offset = civilDay(at) - civilDay(now);
  if (late) return { late: true, text: offset >= -1 ? `Overdue ${clock}` : `Overdue ${dateTime(iso)}` };
  if (offset === 0) return { late: false, text: `Today ${clock}` };
  if (offset === 1) return { late: false, text: `Tomorrow ${clock}` };
  return { late: false, text: dateTime(iso) };
}

function firstName(name: string): string {
  return name.trim().split(/\s+/)[0] || name;
}

function currencyTotals(deals: Deal[]): string {
  if (!deals.length) return money(0, "USD");
  const totals = new Map<string, number>();
  for (const deal of deals) {
    const currency = deal.currency.toUpperCase();
    totals.set(currency, (totals.get(currency) ?? 0) + deal.value_cents);
  }
  return [...totals].sort(([a], [b]) => a.localeCompare(b))
    .map(([currency, cents]) => money(cents, currency)).join(" · ");
}

function summary(stages: StageColumn[]): string {
  const open = stagesForFilter(stages, "open").flatMap((stage) => stage.deals);
  const deals = open.length === 1 ? "1 open deal" : `${open.length} open deals`;
  return `${deals} · ${currencyTotals(open)}`;
}

function useMenu(open: boolean, onClose: () => void) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (event: PointerEvent) => {
      if (!box.current?.contains(event.target as Node)) onClose();
    };
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("pointerdown", close);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("pointerdown", close);
      window.removeEventListener("keydown", onKey);
    };
  }, [open, onClose]);
  return box;
}

function OwnerMenu({ users, ownerId, onChoose }: {
  users: { id: number; name: string }[];
  ownerId: number | null;
  onChoose: (id: number | null) => void;
}) {
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  const box = useMenu(open, close);
  const current = users.find((user) => user.id === ownerId);
  return (
    <div className="cx-filter-one" ref={box}>
      <button type="button" className="cx-filter" aria-expanded={open} aria-haspopup="menu" onClick={() => setOpen((value) => !value)}>
        <Icon d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm7 0h6m-3-3v6" size={16} />
        <span>{current ? current.name : "All owners"}</span>
      </button>
      {open && <div className="cx-dismiss-menu" aria-hidden="true" onClick={close} />}
      {open && (
        <div className="cx-menu cx-filter-menu" role="menu" aria-label="Owner">
          <button type="button" role="menuitemradio" aria-checked={ownerId == null} onClick={() => { onChoose(null); close(); }}>All owners</button>
          {users.map((user) => (
            <button key={user.id} type="button" role="menuitemradio" aria-checked={ownerId === user.id} onClick={() => { onChoose(user.id); close(); }}>
              {user.name}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function StagePick({ stage, stages, onPick }: {
  stage: StageColumn;
  stages: StageColumn[];
  onPick: (index: number) => void;
}) {
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  const box = useMenu(open, close);
  return (
    <div className="cx-filter-one" ref={box}>
      <button
        type="button"
        className="cx-stage-pick"
        id={`st-${stage.id}`}
        aria-expanded={open}
        aria-haspopup="menu"
        onClick={() => setOpen((value) => !value)}
      >
        <span>{stageName(stage.key, stage.name)}</span>
        <Badge>{stage.deals.length}</Badge>
        <span aria-hidden="true">▾</span>
      </button>
      {open && <div className="cx-dismiss-menu" aria-hidden="true" onClick={close} />}
      {open && (
        <div className="cx-menu cx-filter-menu" role="menu" aria-label="View stage">
          {stages.map((item, index) => (
            <button
              key={item.id}
              type="button"
              role="menuitemradio"
              aria-checked={item.id === stage.id}
              onClick={() => { onPick(index); close(); }}
            >
              {stageName(item.key, item.name)} <Badge>{item.deals.length}</Badge>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function PipelineCard({ deal, selected, ownerName, age, message, task, dragging, pending, stages, onKeyDown, onPointerDown, onOpen, onMove, onMenu }: {
  deal: Deal;
  selected: boolean;
  ownerName?: string;
  age: string;
  message?: string;
  task: { late: boolean; text: string } | null;
  dragging: boolean;
  pending: boolean;
  stages: StageColumn[];
  onKeyDown: (event: KeyboardEvent<HTMLElement>) => void;
  onPointerDown: (event: ReactPointerEvent<HTMLElement>) => void;
  onOpen: () => void;
  onMove: (deal: Deal, stageId: number) => void;
  onMenu: () => void;
}) {
  return (
    <li
      className="cx-deal"
      data-deal-id={deal.id}
      data-dragging={dragging ? "" : undefined}
      data-busy={pending ? "" : undefined}
      aria-current={selected ? "true" : undefined}
      aria-busy={pending}
      aria-keyshortcuts="Space Enter"
      tabIndex={0}
      onKeyDown={onKeyDown}
      onPointerDown={onPointerDown}
      onClick={onOpen}
    >
      <span className="cx-pipe-avatar" aria-hidden="true"><Avatar name={deal.contact.name} /></span>
      <div className="cx-pipe-who">
        <h3>{deal.contact.name}</h3>
        <p>{deal.title}</p>
      </div>
      {age && <span className="cx-age">{age}</span>}
      <div className="cx-pipe-value">
        <strong className="cx-num">{money(deal.value_cents, deal.currency)}</strong>
        {deal.pending_proposals > 0 && <Badge tone="agent">Suggestion</Badge>}
      </div>
      {message != null && (
        <p className="cx-card-preview">
          <Icon d="M4 6h16v10H8l-4 3Z" size={14} />
          <span>{message}</span>
        </p>
      )}
      <div className="cx-deal-foot">
        {task && <span className="cx-due" data-late={task.late ? "" : undefined}>{task.text}</span>}
        {ownerName
          ? <span className="cx-card-owner" title={ownerName}><span aria-hidden="true"><Avatar name={ownerName} /></span>{firstName(ownerName)}</span>
          : <Badge>Unassigned</Badge>}
        <MoveMenu deal={deal} stages={stages} onMove={onMove} onInteract={onMenu} />
      </div>
    </li>
  );
}

export function Board({ api, selected, onOpenDeal, now }: { api: BoardApi; selected?: number; onOpenDeal?: (deal: Deal) => void; now?: number }) {
  const store = useMemo(() => createBoardStore(api, { stageNames: namesByKey() }), [api]);
  const state = useSyncExternalStore(store.subscribe, store.getState);
  const [lift, setLift] = useState(idle);
  const [query, setQuery] = useState("");
  const [ownerId, setOwnerId] = useState<number | null>(null);
  const [attention, setAttention] = useState(false);
  const [view, setView] = useState<"board" | "list">("board");
  const [cursor, setCursor] = useState(0);
  const initialDeal = useRef(selected);
  const [showWon, setShowWon] = useState(false);
  const [showLost, setShowLost] = useState(false);
  const [narrow, setNarrow] = useState(() => typeof matchMedia === "function" && matchMedia("(max-width: 760px)").matches);
  const [chats, setChats] = useState<Conversation[] | null>(null);
  const [chatError, setChatError] = useState(false);
  const [chatRetry, setChatRetry] = useState(0);
  const root = useRef<HTMLDivElement>(null);
  const refocus = useRef<number | null>(null);
  const canceledCard = useRef<number | null>(null);
  const { drag, onPointerDown, wasDragged } = useDrag(root, state.stages,
    (drop) => void store.move(drop.dealId, drop.stageId, drop.index));
  const clock = now ?? Date.now();

  useEffect(() => {
    void store.refresh();
  }, [api, store]);

  useEffect(() => {
    let sequence = 0;
    const pullChats = async () => {
      if (!api.listConversations) return;
      const request = ++sequence;
      try {
        const rows = await api.listConversations();
        if (request !== sequence) return;
        setChats(rows);
        setChatError(false);
      } catch {
        if (request !== sequence) return;
        setChats(null);
        setAttention(false);
        setChatError(true);
      }
    };
    setChats(null);
    setChatError(!api.listConversations);
    void pullChats();
    const stop = api.subscribe(() => {
      void store.refresh();
      void pullChats();
    });
    return () => { ++sequence; stop(); };
  }, [api, store, chatRetry]);

  useEffect(() => {
    const media = matchMedia("(max-width: 760px)");
    const apply = () => setNarrow(media.matches);
    apply();
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, []);

  useLayoutEffect(() => {
    if (canceledCard.current !== null) {
      const restored = root.current?.querySelector<HTMLElement>(`[data-deal-id="${canceledCard.current}"]`);
      if (restored) {
        restored.focus();
        canceledCard.current = null;
        refocus.current = null;
      }
      return;
    }
    if (refocus.current === null) return;
    const card = root.current?.querySelector<HTMLElement>(`[data-deal-id="${refocus.current}"]`);
    if (document.activeElement === document.body || !document.activeElement) card?.focus();
    if (lift.mode === "idle" && !state.pending.has(refocus.current)) refocus.current = null;
  });

  useEffect(() => {
    if (lift.mode !== "lifted") return;
    const cancel = () => setLift(idle);
    window.addEventListener("pointerdown", cancel);
    return () => window.removeEventListener("pointerdown", cancel);
  }, [lift.mode]);

  useEffect(() => {
    if (!initialDeal.current || !state.stages.length) return;
    const index = stagesForFilter(state.stages, "open").findIndex(stage =>
      stage.deals.some(deal => deal.id === initialDeal.current));
    initialDeal.current = undefined;
    if (index >= 0) setCursor(index);
  }, [state.stages]);

  const chatsById = useMemo(() => new Map((chats ?? []).map((chat) => [chat.id, chat])), [chats]);
  const preview = drag ?? (lift.mode === "lifted" ? lift : null);
  const shown = preview ? applyMove(state.stages, preview.dealId, preview.stageId, preview.index) : state.stages;
  const filtered = filterStages(shown, { query, ownerId, attention: attention && chats !== null, now: clock }, chatsById);
  const openStages = filtered.filter((stage) => stage.kind === "open");
  const wonStages = filtered.filter((stage) => stage.kind === "won");
  const lostStages = filtered.filter((stage) => stage.kind === "lost");
  const at = openStages.length === 0 ? 0 : Math.min(cursor, openStages.length - 1);
  const closedOnPhone = narrow && showWon ? wonStages : narrow && showLost ? lostStages : null;
  const columns = closedOnPhone ?? (narrow
    ? openStages.slice(at, at + 1)
    : [...openStages, ...(showWon ? wonStages : []), ...(showLost ? lostStages : [])]);
  const names = new Map(state.users.map((user) => [user.id, user.name]));

  function revealStage(stageId: number) {
    const index = openStages.findIndex(stage => stage.id === stageId);
    if (index >= 0) setCursor(index);
    const won = wonStages.some(stage => stage.id === stageId);
    const lost = lostStages.some(stage => stage.id === stageId);
    if (narrow || won) setShowWon(won);
    if (narrow || lost) setShowLost(lost);
  }

  useLayoutEffect(() => {
    if (preview) revealStage(preview.stageId);
  }, [preview?.stageId, narrow]);

  function messageFor(deal: Deal): string | undefined {
    if (!chats || deal.conversation_id == null) return undefined;
    return chatsById.get(deal.conversation_id)?.last_message?.body?.trim() || "No messages yet";
  }

  function onKeyDown(event: KeyboardEvent<HTMLElement>, dealId: number) {
    if (event.target !== event.currentTarget) return;
    if (lift.mode === "idle" && event.key === "Enter") {
      const deal = state.stages.flatMap((stage) => stage.deals).find((item) => item.id === dealId);
      if (deal) onOpenDeal?.(deal);
      return;
    }
    if (lift.mode === "idle" && state.pending.has(dealId)) return;
    if (lift.mode === "lifted" && lift.dealId !== dealId) return;
    const step = keyboard(lift, event.key, state.stages, dealId);
    if (step.state === lift && !step.action) return;
    if (event.key !== "Tab") event.preventDefault();
    refocus.current = event.key === "Tab" ? null : dealId;
    setLift(step.state);
    if (step.action?.type === "cancel" && event.key === "Escape") canceledCard.current = dealId;
    if (step.action?.type === "cancel" && narrow) {
      const origin = state.stages.find(stage => stage.deals.some(deal => deal.id === dealId));
      if (origin) revealStage(origin.id);
    }
    if (step.say) store.say(step.say);
    if (step.action?.type === "drop") void store.move(step.action.dealId, step.action.stageId, step.action.index);
  }

  function moveFromMenu(deal: Deal, stageId: number) {
    setLift(idle);
    refocus.current = deal.id;
    if (narrow) revealStage(stageId);
    void store.move(deal.id, stageId, 0);
  }

  function toggleClosed(kind: "won" | "lost") {
    if (kind === "won") {
      setShowWon((value) => !value);
      if (narrow) setShowLost(false);
      return;
    }
    setShowLost((value) => !value);
    if (narrow) setShowWon(false);
  }

  function renderCard(deal: Deal) {
    const owner = deal.owner_id == null ? undefined : names.get(deal.owner_id);
    return (
      <PipelineCard
        key={deal.id}
        deal={deal}
        selected={deal.id === selected}
        ownerName={owner}
        age={ageLabel(deal.stage_entered_at, clock, narrow)}
        message={messageFor(deal)}
        task={taskLabel(deal.next_task_due_at, clock)}
        dragging={preview?.dealId === deal.id}
        pending={state.pending.has(deal.id)}
        stages={state.stages}
        onKeyDown={(event) => onKeyDown(event, deal.id)}
        onPointerDown={(event) => { if (view === "board" && !state.pending.has(deal.id)) onPointerDown(event, deal.id); }}
        onOpen={() => { if (!wasDragged()) onOpenDeal?.(deal); }}
        onMove={moveFromMenu}
        onMenu={() => setLift(idle)}
      />
    );
  }

  const tools = (
    <div className="cx-pipe-tools">
      <label className="cx-search">
        <span className="cx-sr">Search deals</span>
        <Icon d="M11 19a8 8 0 1 1 0-16 8 8 0 0 1 0 16Zm9.5 2.5-4.3-4.3" size={16} />
        <input value={query} placeholder="Search deals" onChange={(event) => { setQuery(event.target.value); setCursor(0); }} />
      </label>
      <OwnerMenu users={state.users} ownerId={ownerId} onChoose={setOwnerId} />
      <button type="button" className="cx-filter" disabled={chats === null} aria-pressed={attention && chats !== null} onClick={() => setAttention(value => !value)}>
        Needs attention
      </button>
      <div className="cx-layout" role="group" aria-label="Layout">
        <button type="button" className="cx-filter" aria-pressed={view === "board"} onClick={() => setView("board")}>Board</button>
        <button type="button" className="cx-filter" aria-pressed={view === "list"} onClick={() => setView("list")}>List</button>
      </div>
    </div>
  );

  const rails = (
    <div className="cx-closed">
      <button type="button" className="cx-rail" aria-expanded={showWon} onClick={() => toggleClosed("won")}>
        Won <Badge>{dealsIn(wonStages)}</Badge>
        <span aria-hidden="true">{showWon ? "▾" : "›"}</span>
      </button>
      <button type="button" className="cx-rail" aria-expanded={showLost} onClick={() => toggleClosed("lost")}>
        Lost <Badge>{dealsIn(lostStages)}</Badge>
        <span aria-hidden="true">{showLost ? "▾" : "›"}</span>
      </button>
    </div>
  );

  if (state.status === "loading") {
    return (
      <div className="cx-pipeline">
        <div className="cx-head"><h1>Pipeline</h1></div>
        <div className="cx-board" aria-busy="true">{[0, 1, 2].map((item) => (
          <div className="cx-col" key={item}><Skeleton label="Loading the pipeline" /><Skeleton /></div>
        ))}</div>
      </div>
    );
  }
  if (state.status === "signed-out") {
    return (
      <div className="cx-pipeline">
        <div className="cx-head"><h1>Pipeline</h1></div>
        <Notice tone="warn" action={<a className="cx-btn" href={crmHref("/sign-in")}>Sign in</a>}>Sign in to see the pipeline.</Notice>
      </div>
    );
  }
  if (state.status === "error") {
    return (
      <div className="cx-pipeline">
        <div className="cx-head"><h1>Pipeline</h1></div>
        <Notice tone="risk" action={<Button onClick={() => void store.retry()}>Try again</Button>}>The pipeline could not be loaded.</Notice>
      </div>
    );
  }

  const contacts = new Map([...state.stages.flatMap(stage => stage.deals), ...(chats ?? [])]
    .map(({ contact }) => [contact.id, contact]));
  const choices = [...contacts.values()].map(c => ({ id: c.id, name: c.name.trim() || c.phone || "Unnamed contact" }))
    .sort((a, b) => a.name.localeCompare(b.name, "en-US"));
  const anyDeal = state.stages.some((stage) => stage.deals.length > 0);
  const visible = dealsIn(filtered);
  let note: ReactNode = null;
  if (state.alert) note = <Notice tone="risk">{state.alert}</Notice>;
  else if (!anyDeal) note = <Notice>No deals yet.</Notice>;
  else if (visible === 0) note = <Notice>No deals match these filters.</Notice>;

  return (
    <div className="cx-pipeline" data-layout={view}>
      <header className="home-top cx-pipe-head">
        <Icon d="M3 4h18v16H3zM10 4v16" size={16} />
        <h1>Pipeline</h1>
        <span>{summary(filtered)}</span>
        {api.createDeal && <NewDeal contacts={choices} create={api.createDeal} onCreated={deal => {
          void store.refresh();
          onOpenDeal?.(deal);
        }} />}
      </header>
      {tools}
      {chatError && <Notice tone="warn" action={api.listConversations && <Button onClick={() => setChatRetry(n => n + 1)}>Retry</Button>}>
        Conversation data is unavailable. The Needs attention filter is paused.
      </Notice>}
      <p className="cx-sr">Move to opens the stage list. Drag a card on a computer, or use Space and the arrow keys.</p>
      {note}
      {lift.mode === "lifted" && (
        <div className="cx-notice" aria-hidden="true">Card lifted: arrow keys move it, Space or Enter drops it, Esc cancels.</div>
      )}
      <div className="cx-pipeline-body" ref={root}>
        {view === "board" ? (
          <div className="cx-board-clip">
            <div className="cx-board">
              {columns.map((stage) => {
                const paging = narrow && !closedOnPhone && openStages.length > 0;
                return (
                  <section key={stage.id} className="cx-col" data-kind={stage.kind} data-stage={stage.key} data-stage-id={stage.id} aria-labelledby={`st-${stage.id}`}>
                    {paging && <p className="cx-view-stage">View stage · {at + 1} of {openStages.length}</p>}
                    <header>
                      {paging && (
                        <button type="button" className="cx-stage-nav" aria-label="Previous stage" disabled={at <= 0} onClick={() => setCursor(Math.max(0, at - 1))}>‹</button>
                      )}
                      <div className="cx-stage-title">
                        {paging ? (
                          <StagePick stage={stage} stages={openStages} onPick={setCursor} />
                        ) : (
                          <h2 id={`st-${stage.id}`}>{stageName(stage.key, stage.name)} <Badge>{stage.deals.length}</Badge></h2>
                        )}
                        <span className="cx-col-total cx-num">{currencyTotals(stage.deals)}</span>
                      </div>
                      {paging && (
                        <button type="button" className="cx-stage-nav" aria-label="Next stage" disabled={at >= openStages.length - 1} onClick={() => setCursor(Math.min(openStages.length - 1, at + 1))}>›</button>
                      )}
                    </header>
                    <ol className="cx-scroll-hint" aria-label={`${stageName(stage.key, stage.name)} deals`}>
                      {stage.deals.length === 0 && <li className="cx-empty">No deals here</li>}
                      {stage.deals.map((deal) => renderCard(deal))}
                    </ol>
                  </section>
                );
              })}
            </div>
          </div>
        ) : (
          <div className="cx-pipe-list">
            <table aria-label="Deals">
              <thead><tr><th scope="col">Customer</th><th scope="col">Value</th><th scope="col">Next task</th>
                <th scope="col">Owner</th><th scope="col">Stage</th></tr></thead>
              <tbody>{[...openStages, ...(showWon ? wonStages : []), ...(showLost ? lostStages : [])].flatMap(stage =>
                stage.deals.map(deal => {
                  const task = taskLabel(deal.next_task_due_at, clock);
                  const owner = deal.owner_id == null ? null : names.get(deal.owner_id);
                  return <tr key={deal.id} aria-current={selected === deal.id ? "true" : undefined}
                    onClick={() => onOpenDeal?.(deal)}>
                    <th scope="row"><button type="button" data-deal-id={deal.id}>
                      <Avatar name={deal.contact.name} /><span>{deal.contact.name}<small>{deal.title}</small></span>
                    </button></th>
                    <td className="cx-num">{money(deal.value_cents, deal.currency)}</td>
                    <td><span className="cx-due" data-late={task?.late ? "" : undefined}>{task?.text ?? "No task"}</span></td>
                    <td>{owner ?? "Unassigned"}</td>
                    <td><span className="cx-stage-cell" data-stage={stage.key}>{stageName(stage.key, stage.name)}</span></td>
                  </tr>;
                })
              )}</tbody>
            </table>
          </div>
        )}
        {rails}
      </div>
      <div className="cx-sr" role="status" aria-live="polite">{state.announce}</div>
    </div>
  );
}
