import { useState } from "react";
import { Avatar, Icon } from "../components/identity";
import { timeShort } from "../lib/format";
import type { Conversation } from "../lib/types";
import { contactLabel, dayLabel, paths } from "./inbox";

export function InboxList({ chats, active, now, onSelect }: {
  chats: Conversation[]; active?: number; now: number; onSelect: (id: number) => void;
}) {
  const [query, setQuery] = useState("");
  const [awaiting, setAwaiting] = useState(false);
  const [filters, setFilters] = useState(false);
  const [mode, setMode] = useState("");
  const q = query.trim().toLowerCase();
  const digits = /^[+()\s\d-]+$/.test(q) ? q.replace(/\D/g, "") : "";
  const matches = chats.filter(c => {
    if (mode && c.mode !== mode) return false;
    return contactLabel(c.contact).toLowerCase().includes(q) ||
      !!digits && c.contact.phone?.replace(/\D/g, "").includes(digits) ||
      c.last_message?.body.toLowerCase().includes(q);
  });
  const waiting = matches.filter(c => c.last_message?.direction === "in");
  const visible = awaiting ? waiting : matches;
  return <section className="inbox-list" aria-label="Conversation list">
    <div className="inbox-search"><Icon d={paths.search} size={16} />
      <input type="search" aria-label="Search conversations" placeholder="Search conversations"
        value={query} onChange={e => setQuery(e.target.value)} />
    </div>
    <div className="inbox-tabs">
      <button aria-pressed={!awaiting} onClick={() => setAwaiting(false)}>All <small>{matches.length}</small></button>
      <button aria-pressed={awaiting} onClick={() => setAwaiting(true)}>Awaiting reply <small>{waiting.length}</small></button>
      <button className="inbox-filters" aria-label="Filter by conversation mode" aria-expanded={filters}
        data-active={!!mode} onClick={() => setFilters(!filters)}><Icon d={paths.sliders} size={16} /></button>
    </div>
    {filters && <label className="inbox-mode-filter">Mode <select value={mode} onChange={e => setMode(e.target.value)}>
      <option value="">All modes</option><option value="agent">Agent</option><option value="human">Human</option>
    </select></label>}
    <div className="inbox-rows">
      {visible.length === 0 && <p className="inbox-empty">No conversations match.</p>}
      {visible.map(c => {
        const name = contactLabel(c.contact);
        const message = c.last_message;
        const day = message && dayLabel(message.created_at, now);
        return <button className="inbox-row" key={c.id} aria-current={active === c.id ? "true" : undefined}
          onClick={() => onSelect(c.id)}>
          <Avatar name={name} /><span className="inbox-row-copy">
            <span className="inbox-row-line"><strong>{name}</strong>
              {message && <time dateTime={message.created_at}>{day === "Today" ? timeShort(message.created_at) : day}</time>}
            </span>
            <span className="inbox-preview">
              {message?.direction === "out" && <Icon d={message.author === "agent" ? paths.agent : paths.reply} size={13} />}
              <span>{message?.body || "No messages yet"}</span>
              {message?.direction === "in" && <i aria-label="Awaiting reply" />}
            </span>
          </span>
        </button>;
      })}
    </div>
  </section>;
}
