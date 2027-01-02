import { crmHref } from "../nav.js";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "../components";
import { dateTime } from "../lib/display-format.js";
import type { Message } from "../lib/types";
import type { Task } from "../demo/api";
import { api, clock, failure, type Action } from "./data";

export function Tasks({ tasks, dealId, busy, act }: { tasks: Task[]; dealId: number; busy: boolean; act: Action }) {
  const [title, setTitle] = useState("");
  const [due, setDue] = useState("");
  return <section aria-label="Deal tasks">
    {tasks.length ? <ul className="deal-tasks">{tasks.map(t => <li key={t.id}><label>
      <input type="checkbox" checked={!!t.done_at} disabled={busy || !!t.done_at} onChange={() => act(() => api.finishTask(t.id))} />
      <span>{t.title}<small>{!t.done_at && Date.parse(t.due_at) < clock() && "Overdue · "}{dateTime(t.due_at)}</small></span>
    </label></li>)}</ul> : <p>No tasks yet.</p>}
    <form className="deal-task-form" onSubmit={async event => {
      event.preventDefault();
      if (!title.trim() || !due) return;
      if (await act(() => api.createTask(dealId, { title: title.trim(), due_at: new Date(due).toISOString() }))) {
        setTitle(""); setDue("");
      }
    }}>
      <label>New task<input required maxLength={200} value={title} disabled={busy} onChange={e => setTitle(e.target.value)} /></label>
      <label>Due date and time<input type="datetime-local" required value={due} disabled={busy} onChange={e => setDue(e.target.value)} /></label>
      <Button type="submit" disabled={busy || !title.trim() || !due}>Add task</Button>
    </form>
  </section>;
}

export function Conversation({ id }: { id: number }) {
  const [messages, setMessages] = useState<Message[]>();
  const [error, setError] = useState("");
  const seq = useRef(0);
  const refresh = useCallback(async () => {
    const request = ++seq.current;
    try {
      const page = await api.listMessages(id);
      if (request === seq.current) { setMessages(page); setError(""); }
    } catch (err) { if (request === seq.current) { setMessages(undefined); setError(failure(err)); } }
  }, [id]);
  useEffect(() => {
    void refresh();
    const off = api.subscribe(refresh);
    return () => { ++seq.current; off(); };
  }, [refresh]);
  return <section aria-label="Recent messages" className="deal-chat">
    <a href={crmHref(`/conversations?id=${id}`)}>Open conversation →</a>
    {error ? <p role="alert">{error} <Button onClick={refresh}>Retry</Button></p> : !messages ? <p role="status">Loading messages…</p> :
      !messages.length ? <p>No messages yet.</p> : messages.map(m => <article data-side={m.direction} key={m.id}>
        <strong>{m.author === "agent" ? "Agent" : m.author === "customer" ? "Customer" : "Sales team"}</strong>
        <p>{m.body}</p><small>{dateTime(m.created_at)}</small>
        {m.sources.map(s => <details key={s.chunk_id}><summary>{s.document_title}</summary><q>{s.quote}</q></details>)}
      </article>)}
  </section>;
}
