import { crmHref } from "../nav.js";
import { useState } from "react";
import { Avatar, Button, Notice, Proof } from "../components";
import { Icon } from "../components/identity";
import type { DealActivity, DealEvent } from "../demo/api";
import type { StageColumn } from "../lib/types";
import { dateTime, money, timeShort } from "../lib/display-format.js";
import { describeEvent, lookup, queueChange } from "../workspace/logic.js";
import { api, clock, useDeal } from "./data";
import { Conversation, Tasks } from "./DealTabs";
import { SuggestionGuide } from "./SuggestionGuide";
import "./deals.css";

type ActivityRow = DealActivity & { event?: DealEvent; detail?: string; quote?: string };

export function DealDetails({ id, expand, close, guided }: { id: number; guided?: boolean; expand?: () => void; close?: () => void }) {
  const { data, error, act, busy, refresh } = useDeal(id);
  const [tab, setTab] = useState(() => new URLSearchParams(location.search).get("tab") === "tasks" ? "Tasks" : "Activity");
  const [confirmArchive, setConfirmArchive] = useState<number>();
  const bar = <header className="deal-toolbar"><strong>Deal details</strong>
    {expand && <Button onClick={expand} aria-label="Open full page" title="Open full page">↗</Button>}
    {close ? <Button onClick={close} className="deal-close" aria-label="Back to pipeline"><span aria-hidden="true">←</span> Back to pipeline</Button> :
      <a href={crmHref("/pipeline")}>Back to pipeline</a>}
  </header>;
  if (!data) return <section className="deal-sheet">{bar}{error ? <Notice tone="risk" action={<Button onClick={refresh}>Retry</Button>}>{error}</Notice> :
    <p className="deal-body" role="status">Loading deal…</p>}</section>;
  const { deal, board, events, tasks, approved, pending, activity } = data;
  const name = deal.contact.name.trim() || deal.contact.phone || "Unnamed contact";
  const names = lookup(board);
  const move = (s: StageColumn) => act(() => api.moveDeal(id, {
    stage_id: s.id, version: deal.version, above_id: s.deals.at(-1)?.id ?? null, below_id: null,
  }));
  const owner = deal.owner_id == null ? null : names.user(deal.owner_id);
  const days = Math.max(0, Math.floor((clock() - Date.parse(deal.stage_entered_at)) / 86400000));
  const timeline: ActivityRow[] = events.filter(event => event.show_in_activity !== false).map(event => {
    const { who, title, detail } = describeEvent(event, names, deal.currency);
    return {
      key: `event-${event.id}`, created_at: event.created_at, who, event,
      title: event.activity_summary ?? title, detail: event.activity_summary ? undefined : detail,
      quote: approved.find(p => p.id === event.proposal_id)?.evidence.quote,
    };
  });
  if (activity) timeline.push(...activity);
  timeline.sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at) || (b.event?.id ?? 0) - (a.event?.id ?? 0));
  return <section className="deal-sheet" aria-label={`Deal details for ${name}`}>{bar}
    {error && <Notice tone="risk" action={<Button onClick={refresh}>Refresh</Button>}>{error}</Notice>}
    <div className="deal-overview">
      <header className="deal-identity"><Avatar name={name} /><div><h1>{name}</h1><p>{deal.title}</p></div>
        {deal.conversation_id != null && <Button onClick={() => setTab("Conversation")}>Chat</Button>}</header>
      {deal.contact.opted_out && <p>Contact opted out of messages.</p>}
      <dl><div><dt>Deal value</dt><dd className="deal-amount">{money(deal.value_cents, deal.currency)}</dd></div>
        <div><dt>Owner</dt><dd className="deal-owner">{owner && <Avatar name={owner} />}{owner ?? "Unassigned"}</dd></div></dl>
      <div className="deal-stage-caption">
        <span>Stage · {days} {days === 1 ? "day" : "days"} in {names.stage(deal.stage_id)}</span>
        <select value="" disabled={busy} aria-label="Move to stage" onChange={e => {
          const stage = board.stages.find(s => s.id === Number(e.target.value));
          if (stage) void move(stage);
        }}>
          <option disabled value="">Move to</option>
          {board.stages.map(s => <option key={s.id} value={s.id} disabled={s.id === deal.stage_id}>{names.stage(s.id)}</option>)}
        </select>
      </div>
      <div className="deal-stages" role="group" aria-label="Open stages">{board.stages.filter(s => s.kind === "open").map(s =>
        <button key={s.id} type="button" aria-pressed={s.id === deal.stage_id} disabled={busy || s.id === deal.stage_id}
          style={{ borderColor: `var(--stage-${s.key}, var(--line-strong))` }} onClick={() => move(s)}>
          {s.id === deal.stage_id && <span aria-hidden="true">✓ </span>}{names.stage(s.id)}</button>)}</div>
    </div>
    <nav className="deal-tabs" aria-label="Deal sections">{["Activity", "Conversation", "Tasks"].map(key =>
      <button type="button" key={key} aria-pressed={tab === key} onClick={() => setTab(key)}>{key}
        {key === "Tasks" && <small>{tasks.filter(t => !t.done_at).length}</small>}</button>)}</nav>
    <div className="deal-body">
      {pending.map(p => <article className="deal-suggestion" key={p.id}><strong>
          <Icon d="m10 3 2.1 6.3L19 12l-6.9 2.5L10 21l-2.4-6.5L1 12l6.6-2.7ZM19 2v5m-2.5-2.5h5" size={16} />
          Agent suggestion</strong>
        <h2>{queueChange(p.before, p.after, names, deal.currency)}</h2>
        <Proof body={p.evidence.body} quote={p.evidence.quote} />
        <Button variant="primary" disabled={busy} onClick={() => act(() => api.approve(p.id))}><Icon d="M4 12l5 5L20 6" size={16} />Approve</Button>
        <Button disabled={busy} onClick={() => act(() => api.reject(p.id))}>Reject</Button>
      </article>)}
      {guided && pending.length > 0 && deal.conversation_id != null && <SuggestionGuide conversationId={deal.conversation_id} />}
      {tab === "Activity" && <section aria-label="Deal activity">{!timeline.length ? <p>No activity yet.</p> :
        <ol className="deal-timeline" data-sample={activity ? true : undefined}>{timeline.map(row => {
          const e = row.event;
          const stamp = dateTime(row.created_at);
          return <li key={row.key}><Avatar name={row.who} /><div><header><strong>{row.who}</strong>
            <time dateTime={row.created_at} title={activity ? stamp : undefined}>{activity ? timeShort(row.created_at) : stamp}</time></header>
            <p>{row.title}</p>{row.detail && <small>{row.detail}</small>}{row.quote && <blockquote>{row.quote}</blockquote>}
            {e?.can_undo && <Button size="sm" disabled={busy} onClick={() => {
              if (e.action === "created" && confirmArchive !== e.id) { setConfirmArchive(e.id); return; }
              setConfirmArchive(undefined);
              void act(() => api.undo(e.id));
            }}>{confirmArchive === e.id ? "Confirm removal from pipeline" : "Undo"}</Button>}
            {e && confirmArchive === e.id && <Button size="sm" onClick={() => setConfirmArchive(undefined)}>Cancel</Button>}
          </div></li>;
        })}</ol>}</section>}
      {tab === "Conversation" && (deal.conversation_id == null ? <p>No linked conversation.</p> : <Conversation key={deal.conversation_id} id={deal.conversation_id} />)}
      {tab === "Tasks" && <Tasks dealId={id} tasks={tasks} busy={busy} act={act} />}
    </div></section>;
}
