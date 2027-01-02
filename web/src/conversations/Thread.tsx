import { Fragment, useCallback, useLayoutEffect, useRef, useState } from "react";
import { Avatar, Icon } from "../components/identity";
import { Button } from "../components";
import { timeShort } from "../lib/format";
import type { Conversation, Message } from "../lib/types";
import { contactLabel, dayLabel, errorLabel, inbox, paths, useSnapshot } from "./inbox";

export type RunAction = (work: () => Promise<unknown>) => Promise<boolean>;

function Bubble({ message }: { message: Message }) {
  const { author, sources } = message;
  return <article className="inbox-bubble" data-direction={message.direction} aria-label={author === "user" ? "Sales team" : author}>
    {message.direction === "out" && <strong className="inbox-author">
      {author === "agent" && <Icon d={paths.agent} size={15} />}{author === "agent" ? "Agent" : "Sales team"}
    </strong>}
    <div className="inbox-body">{message.body} <time dateTime={message.created_at} title={message.status}>{timeShort(message.created_at)}</time></div>
    {message.status === "failed" && <small role="status">Message failed to send</small>}
    {sources.map((source, i) => <details className="inbox-source" key={source.chunk_id + "-" + i}>
      <summary><Icon d={paths.file} size={14} /><span>Source · {source.document_title}</span><Icon d={paths.chevron} size={13} /></summary>
      <blockquote>{source.quote}</blockquote>
    </details>)}
  </article>;
}

export function Thread({ chat, now, revision, busy, run, draft, setDraft, onBack, onContact, retry }: {
  chat: Conversation; now: number; revision: number; busy: boolean; run: RunAction; draft: string;
  setDraft: (s: string) => void; onBack: () => void; onContact: () => void; retry: () => void;
}) {
  const read = useCallback(() => inbox.listMessages(chat.id), [chat.id]);
  const snapshot = useSnapshot(read, revision);
  const [older, setOlder] = useState<Message[]>([]);
  const [startReached, setStartReached] = useState(false);
  const [paging, setPaging] = useState(false);
  const [pageError, setPageError] = useState("");
  const thread = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const anchor = useRef<number | null>(null);
  const pages = [...older, ...(snapshot?.data ?? [])];
  const messages = Array.from(new Map(pages.map(m => [m.id, m])).values()).sort((a, b) => a.id - b.id);
  const first = messages[0];
  const last = messages.at(-1);
  useLayoutEffect(() => {
    const log = thread.current;
    if (!log) return;
    if (anchor.current !== null) {
      log.scrollTop = log.scrollHeight - anchor.current;
      anchor.current = null;
    } else if (follow.current) log.scrollTop = log.scrollHeight;
  }, [first?.id, last?.id, startReached]);

  async function loadOlder() {
    if (!first || paging) return;
    setPaging(true);
    setPageError("");
    try {
      const rows = await inbox.listMessages(chat.id, { before: first.id });
      const log = thread.current;
      if (log) anchor.current = log.scrollHeight - log.scrollTop;
      setOlder(current => [...rows, ...current]);
      setStartReached(rows.length < 50);
    } catch (error) { setPageError(errorLabel(error)); }
    finally { setPaging(false); }
  }

  const agent = chat.mode === "agent";
  const reason = chat.contact.opted_out ? errorLabel({ code: "opted_out" })
    : !(Date.parse(chat.window_open_until ?? "") > now) ? errorLabel({ code: "window_closed" }) : "";
  const name = contactLabel(chat.contact);
  const toggle = () => run(() => inbox.setMode(chat.id, { mode: agent ? "human" : "agent" }));
  return <section className="inbox-thread" aria-label={`Conversation with ${name}`}>
    <header className="inbox-thread-head">
      <button className="inbox-icon inbox-back" aria-label="Back to conversations" onClick={onBack}><Icon d={paths.back} /></button>
      <Avatar name={name} /><div className="inbox-who"><strong>{name}</strong><small>WhatsApp</small></div>
      <span className="inbox-channel"><Icon d={agent ? paths.agent : paths.person} size={15} />{agent ? "Agent mode" : "Human mode"}</span>
      <button className="inbox-icon" aria-label="Show contact details" title="Show contact details" onClick={onContact}><Icon d={paths.panel} size={17} /></button>
    </header>
    <div className="inbox-log" ref={thread} role="log" aria-label="Messages" aria-live="polite"
      onScroll={e => { const el = e.currentTarget; follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 30; }}>
      {!snapshot && <p className="inbox-empty">Loading messages…</p>}
      {snapshot?.error && <p role="alert">{snapshot.error} <button onClick={retry}>Retry</button></p>}
      {snapshot?.data && <>
        {!startReached && snapshot.data.length === 50 && <Button disabled={paging} onClick={loadOlder}>Load earlier messages</Button>}
        {pageError && <p role="alert">{pageError}</p>}
        {!messages.length && <p className="inbox-empty">No messages yet.</p>}
        {messages.map((message, i) => {
          const day = dayLabel(message.created_at, now, true);
          const previous = messages[i - 1];
          return <Fragment key={message.id}>
            {(!previous || dayLabel(previous.created_at, now, true) !== day) && <div className="inbox-date">{day}</div>}
            <Bubble message={message} />
          </Fragment>;
        })}
      </>}
    </div>
    <div className="inbox-composer">
      {reason && <p className="inbox-restriction" role="status">{reason}</p>}
      {agent ? <div className="inbox-takeover"><div><strong>Agent replies are on</strong><small>Take over to reply yourself.</small></div>
        <Button variant="primary" disabled={busy} onClick={toggle}><Icon d={paths.person} size={15} />Take over conversation</Button>
      </div> : <form onSubmit={async e => {
        e.preventDefault();
        if (busy || reason || !draft.trim()) return;
        if (await run(() => inbox.sendMessage(chat.id, { body: draft.trim() }))) setDraft("");
      }}>
        <textarea aria-label="Your reply" placeholder="Write a reply…" maxLength={4096} rows={2}
          value={draft} disabled={busy || !!reason} onChange={e => setDraft(e.target.value)} />
        <div className="inbox-compose-actions"><Button disabled={busy} onClick={toggle}>Return to agent</Button>
          <Button variant="primary" type="submit" disabled={busy || !!reason || !draft.trim()}>Send reply</Button></div>
      </form>}
    </div>
  </section>;
}
