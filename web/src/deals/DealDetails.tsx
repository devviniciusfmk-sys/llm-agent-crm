import { crmHref } from "../nav.js";
import { useState } from "react";
import { Avatar, Button, Notice, Proof } from "../components";
import { dateTime, money } from "../lib/display-format.js";
import { describeEvent, lookup, queueChange } from "../d3/logic.js";
import { api, clock, useDeal } from "./data";
import { Conversation, Tasks } from "./DealTabs";
import { SuggestionGuide } from "./SuggestionGuide";
import "./deals.css";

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
  const { deal, board, events, tasks, approved, pending } = data;
  const name = deal.contact.name.trim() || deal.contact.phone || "Unnamed contact";
  const names = lookup(board);
  const days = Math.max(0, Math.floor((clock() - Date.parse(deal.stage_entered_at)) / 86400000));
  return <section className="deal-sheet" aria-label={`Deal details for ${name}`}>{bar}
    {error && <Notice tone="risk" action={<Button onClick={refresh}>Refresh</Button>}>{error}</Notice>}
    <div className="deal-overview">
      <header className="deal-identity"><Avatar name={name} /><div><h1>{name}</h1><p>{deal.title}</p></div>
        {deal.conversation_id != null && <Button onClick={() => setTab("Conversation")}>Chat</Button>}</header>
      {pending.map(p => <article className="deal-suggestion" key={p.id}><strong>Agent suggestion</strong>
        <h2>{queueChange(p.before, p.after, names, deal.currency)}</h2>
        <Proof body={p.evidence.body} quote={p.evidence.quote} />
        <Button variant="primary" disabled={busy} onClick={() => act(() => api.approve(p.id))}>Approve</Button>
        <Button disabled={busy} onClick={() => act(() => api.reject(p.id))}>Reject</Button>
        {guided && deal.conversation_id != null && <SuggestionGuide conversationId={deal.conversation_id} />}
      </article>)}
      {deal.contact.opted_out && <p>Contact opted out of messages.</p>}
      <dl><div><dt>Deal value</dt><dd className="deal-amount">{money(deal.value_cents, deal.currency)}</dd></div>
        <div><dt>Owner</dt><dd>{deal.owner_id == null ? "Unassigned" : names.user(deal.owner_id)}</dd></div></dl>
      <p className="deal-stage-caption">Stage · {days} {days === 1 ? "day" : "days"} in {names.stage(deal.stage_id)}</p>
      <div className="deal-stages" role="group" aria-label="Move to stage">{board.stages.map(s =>
        <button key={s.id} type="button" aria-pressed={s.id === deal.stage_id} disabled={busy || s.id === deal.stage_id}
          style={{ borderColor: `var(--stage-${s.key}, var(--line-strong))` }}
          onClick={() => act(() => api.moveDeal(id, { stage_id: s.id, version: deal.version, above_id: s.deals.at(-1)?.id ?? null, below_id: null }))}>
          {s.id === deal.stage_id && "✓ "}{names.stage(s.id)}</button>)}</div>
    </div>
    <nav className="deal-tabs" aria-label="Deal sections">{["Activity", "Conversation", "Tasks"].map(key =>
      <button type="button" key={key} aria-pressed={tab === key} onClick={() => setTab(key)}>{key}
        {key === "Tasks" && <small>{tasks.filter(t => !t.done_at).length}</small>}</button>)}</nav>
    <div className="deal-body">
      {tab === "Activity" && <section aria-label="Deal activity">{!events.length ? <p>No activity yet.</p> :
        <ol className="deal-timeline">{[...events].sort((a,b) => b.created_at.localeCompare(a.created_at) || b.id - a.id).map(e => {
          const event = describeEvent(e, names, deal.currency);
          const quote = approved.find(p => p.id === e.proposal_id)?.evidence.quote;
          return <li key={e.id}><Avatar name={event.who} /><div><header><strong>{event.who}</strong><time dateTime={e.created_at}>{dateTime(e.created_at)}</time></header>
            <p>{event.title}</p>{event.detail && <small>{event.detail}</small>}{quote && <blockquote>{quote}</blockquote>}
            {e.can_undo && <Button size="sm" disabled={busy} onClick={() => {
              if (e.action === "created" && confirmArchive !== e.id) { setConfirmArchive(e.id); return; }
              setConfirmArchive(undefined);
              void act(() => api.undo(e.id));
            }}>{confirmArchive === e.id ? "Confirm removal from pipeline" : "Undo"}</Button>}
            {confirmArchive === e.id && <Button size="sm" onClick={() => setConfirmArchive(undefined)}>Cancel</Button>}
          </div></li>;
        })}</ol>}</section>}
      {tab === "Conversation" && (deal.conversation_id == null ? <p>No linked conversation.</p> : <Conversation key={deal.conversation_id} id={deal.conversation_id} />)}
      {tab === "Tasks" && <Tasks dealId={id} tasks={tasks} busy={busy} act={act} />}
    </div></section>;
}
