import { crmHref } from "../nav.js";
import { useCallback, useState } from "react";
import { Button } from "../components";
import { Avatar, Icon } from "../components/identity";
import { money, timeShort } from "../lib/format";
import { stageName } from "../lib/i18n.js";
import type { Conversation, Deal, Proposal, StageColumn, User } from "../lib/types";
import { contactLabel, dayLabel, displayPhone, inbox, paths, useSnapshot } from "./inbox";
import type { RunAction } from "./Thread";
import { TaskDialog } from "./Dialogs";

function Evidence({ evidence }: { evidence: Proposal["evidence"] }) {
  const { body, quote } = evidence;
  const start = quote ? body.indexOf(quote) : -1;
  return <blockquote>“{start < 0 ? body : <>{body.slice(0, start)}<mark>{quote}</mark>{body.slice(start + quote.length)}</>}”</blockquote>;
}

function changeLabel(p: Proposal, side: Proposal["before"], stages: StageColumn[], users: User[]) {
  if (p.action === "set_value") return money(side.value_cents ?? 0, p.deal.currency);
  if (p.action === "set_owner") return users.find(user => user.id === side.owner_id)?.name ?? "Unassigned";
  const stage = stages.find(s => s.id === side.stage_id);
  return stage ? stageName(stage.key, stage.name) : "Unknown stage";
}

function DealTasks({ deal, now, revision, busy, run, retry }: {
  deal: Deal; now: number; revision: number; busy: boolean; run: RunAction; retry: () => void;
}) {
  const read = useCallback(() => inbox.dealDetail(deal.id), [deal.id]);
  const detail = useSnapshot(read, revision);
  const [adding, setAdding] = useState(false);
  const tasks = detail?.data?.tasks;
  return <section className="inbox-contact-section">
    <header><h3>Tasks {tasks && <small>{tasks.filter(t => !t.done_at).length}</small>}</h3>
      <button className="inbox-icon" aria-label="Add task" onClick={() => setAdding(true)}>+</button></header>
    {adding && <TaskDialog dealId={deal.id} close={() => setAdding(false)} saved={() => { setAdding(false); retry(); }} />}
    {detail?.error ? <p role="alert">{detail.error} <button onClick={retry}>Retry</button></p> : !tasks ?
      <p className="inbox-muted">Loading tasks…</p> : tasks.length === 0 ? <p className="inbox-muted">No tasks yet.</p> :
      <ul className="inbox-tasks">{tasks.map(t => <li key={t.id}><label>
        <input type="checkbox" checked={!!t.done_at} disabled={busy || !!t.done_at}
          onChange={() => run(() => inbox.finishTask(t.id))} />
        <span>{t.title}<small><Icon d={paths.calendar} size={14} />
          <time dateTime={t.due_at}>{dayLabel(t.due_at, now)} {timeShort(t.due_at)}</time></small></span>
      </label></li>)}</ul>}
  </section>;
}

export function ContactPanel({ chat, stages, users, proposals, proposalsError, now, revision, run, busy, close, retry }: {
  chat: Conversation; stages: StageColumn[]; users: User[]; proposals?: Proposal[]; proposalsError?: string; now: number;
  revision: number; run: RunAction; busy: boolean; close: () => void; retry: () => void;
}) {
  const deals = stages.flatMap(s => s.deals).filter(d => d.conversation_id === chat.id || d.contact.id === chat.contact.id);
  const [picked, setPicked] = useState<number>();
  const deal = deals.find(d => d.id === picked) ?? deals[0];
  const owner = users.find(u => u.id === (deal ? deal.owner_id : chat.assignee_id));
  const stage = stages.find(s => s.id === deal?.stage_id);
  const name = contactLabel(chat.contact);
  const days = deal && Math.max(0, Math.floor((now - Date.parse(deal.stage_entered_at)) / 86400000));
  return <aside className="inbox-contact" aria-label="Contact details">
    <section className="inbox-contact-section"><header><h2>Contact</h2>
      <button className="inbox-icon" onClick={close} aria-label="Close contact details"><Icon d={paths.panel} size={16} /></button></header>
      <div className="inbox-contact-person"><Avatar name={name} /><div><strong>{name}</strong>
        {chat.contact.phone && <small>{displayPhone(chat.contact.phone)}</small>}</div></div>
      <div className="inbox-owner"><span>{deal ? "Owner" : "Assignee"}</span>
        <span>{owner && <Avatar name={owner.name} />}{owner?.name ?? "Unassigned"}</span></div>
    </section>
    <section className="inbox-contact-section">
      <header><h3>Deal</h3>{deal && <a href={crmHref(`/ficha?id=${deal.id}`)}>Open deal <Icon d={paths.arrow} size={15} /></a>}</header>
      {deals.length > 1 && <select aria-label="Select deal" value={deal?.id} onChange={e => setPicked(Number(e.target.value))}>
        {deals.map(d => <option key={d.id} value={d.id}>{d.title}</option>)}</select>}
      {deal ? <>
        <p className="inbox-product">{deal.title}</p><strong className="inbox-value">{money(deal.value_cents, deal.currency)}</strong>
        {stage && <div className="inbox-stage"><b><i style={{ background: `var(--stage-${stage.key}, var(--focus))` }} />
          {stageName(stage.key, stage.name)}</b><small>{days} {days === 1 ? "day" : "days"} in stage</small></div>}
        {proposalsError ? <p role="alert">Suggestions are unavailable. <button onClick={retry}>Retry</button></p> :
          !proposals && <p role="status">Loading suggestions…</p>}
        {proposals?.filter(p => p.deal.id === deal.id).map(p =>
          <article className="inbox-suggestion" key={p.id}>
            <strong><Icon d={paths.agent} size={17} />Agent suggestion</strong>
            <div className="inbox-change">{changeLabel(p, p.before, stages, users)} <Icon d={paths.arrow} size={16} /> {changeLabel(p, p.after, stages, users)}</div>
            <Evidence evidence={p.evidence} />
            <div className="inbox-decision">
              <Button variant="primary" disabled={busy} onClick={() => run(() => inbox.approve(p.id))}><Icon d={paths.check} size={15} />Approve</Button>
              <Button disabled={busy} onClick={() => run(() => inbox.reject(p.id))}>Reject</Button>
            </div>
          </article>)}
      </> : <p className="inbox-muted">No linked deal.</p>}
    </section>
    {deal && <DealTasks key={deal.id} {...{ deal, now, revision, busy, run, retry }} />}
  </aside>;
}
