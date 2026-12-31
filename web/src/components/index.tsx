import { Fragment, useEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import type { Deal, Message, Proposal, StageColumn } from "../lib/types";
import { dueLabel, initials, isLate, money, timeShort } from "../lib/format";
import { getLanguage, initLanguage, setLanguage, stageName, text } from "../lib/i18n.js";

export function useLanguage() {
  const [lang, setLang] = useState(getLanguage);
  useEffect(() => {
    initLanguage();
    setLang(getLanguage());
    const onLang = () => setLang(getLanguage());
    window.addEventListener("crm:languagechange", onLang);
    return () => window.removeEventListener("crm:languagechange", onLang);
  }, []);
  return lang;
}

function Icon({ d }: { d: string }) {
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
      <path d={d} />
    </svg>
  );
}

function SolMark() {
  return (
    <svg viewBox="-1 -1 40 32" width="20" height="16" aria-hidden="true" focusable="false">
      <g fill="#FFCB53">
        <rect x="17.2" y="0.2" width="3.6" height="6.2" rx="1.2" />
        <rect x="9.2" y="2.6" width="6.2" height="3" rx="1.15" transform="rotate(58 12.3 4.1)" />
        <rect x="22.6" y="2.6" width="6.2" height="3" rx="1.15" transform="rotate(-58 25.7 4.1)" />
        <rect x="1.2" y="9.4" width="6.6" height="2.8" rx="1.15" transform="rotate(36 4.5 10.8)" />
        <rect x="30.2" y="9.4" width="6.6" height="2.8" rx="1.15" transform="rotate(-36 33.5 10.8)" />
        <rect x="0.6" y="17.4" width="6.4" height="2.8" rx="1.15" />
        <rect x="31" y="17.4" width="6.4" height="2.8" rx="1.15" />
        <path d="M8.8 20.2A10.2 10.2 0 0 1 19 10A10.2 10.2 0 0 1 29.2 20.2Z" />
      </g>
      <rect x="2" y="23.1" width="34" height="2.4" rx="1.2" fill="#83DBC2" />
      <rect x="9.2" y="27.3" width="19.6" height="2.4" rx="1.2" fill="#83DBC2" />
    </svg>
  );
}

const ICONS = {
  board: "M4 5h6v14H4zM14 5h6v6h-6zM14 13h6v6h-6z",
  chats: "M5 6h14v9H8l-3 3z",
  approvals: "M5 12.5l4.2 4.2L19 7.2",
};

function useChrome() {
  const [user, setUser] = useState<{ name: string } | null>(null);
  const [pending, setPending] = useState(0);
  useEffect(() => {
    let alive = true;
    fetch("/api/session", { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then((r) => (r.ok ? r.json() : null))
      .then((s) => { if (alive) setUser(s?.user?.name ? s.user : null); })
      .catch(() => { if (alive) setUser(null); });
    fetch("/api/proposals?status=pending", { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then((r) => (r.ok ? r.json() : []))
      .then((list) => { if (alive && Array.isArray(list)) setPending(list.length); })
      .catch(() => {});
    return () => { alive = false; };
  }, []);
  return { user, pending };
}

async function signOut() {
  const session = await fetch("/api/session", { credentials: "same-origin", headers: { Accept: "application/json" } })
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null);
  if (!session?.csrf_token) {
    location.href = "/entrar";
    return;
  }
  await fetch("/api/logout", {
    method: "POST",
    credentials: "same-origin",
    headers: { "X-CSRF-Token": session.csrf_token },
  });
  location.href = "/entrar";
}

function LanguageSwitch() {
  const lang = useLanguage();
  return (
    <div className="cx-lang" role="group" aria-label={text("Idioma", "Language")}>
      {(["pt", "en"] as const).map((id) => (
        <button key={id} type="button" aria-pressed={lang === id} onClick={() => setLanguage(id)}>{id.toUpperCase()}</button>
      ))}
    </div>
  );
}

function Account({ user, extra }: { user: { name: string } | null; extra?: ReactNode }) {
  const [open, setOpen] = useState(false);
  const buttonRef = useRef<HTMLButtonElement>(null);
  if (!user) {
    return <a className="cx-account-link" href="/entrar">{text("Entrar", "Sign in")}</a>;
  }
  const close = (focus: boolean) => {
    setOpen(false);
    if (focus) buttonRef.current?.focus();
  };
  return (
    <div className="cx-account">
      <button
        ref={buttonRef}
        type="button"
        aria-expanded={open}
        aria-haspopup="menu"
        onClick={() => setOpen((v) => !v)}
      >
        <Avatar name={user.name} />
        <span>{user.name}</span>
      </button>
      {open && (
        <div
          className="cx-menu"
          role="menu"
          onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); close(true); } }}
        >
          <a role="menuitem" href="/painel">{text("Painel", "Panel")}</a>
          {extra}
          <button role="menuitem" type="button" onClick={() => { signOut(); }}>{text("Sair", "Sign out")}</button>
        </div>
      )}
    </div>
  );
}

/** Top bar on the desktop, three links on one bottom row up to 760 px. */
export function Shell({ current, extra, children }: {
  current?: "board" | "chats" | "approvals"; extra?: ReactNode; children: ReactNode;
}) {
  useLanguage();
  const { user, pending } = useChrome();
  const items = [
    ["board", "/", text("Quadro", "Board"), ICONS.board],
    ["chats", "/conversas", text("Conversas", "Conversations"), ICONS.chats],
    ["approvals", "/aprovacoes", text("Aprovações", "Approvals"), ICONS.approvals],
  ] as const;
  return (
    <div className="cx-shell">
      <div className="cx-brand">
        <SolMark />
        <span>Sol do Pampa</span>
        <span className="cx-demo">DEMO</span>
      </div>
      <nav className="cx-nav" aria-label={text("Principal", "Main")}>
        {items.map(([id, href, label, icon]) => (
          <a
            key={id}
            href={href}
            aria-current={current === id ? "page" : undefined}
            aria-label={id === "approvals" && pending > 0 ? `${label}, ${pending}` : undefined}
          >
            <Icon d={icon} />
            <span>{label}</span>
            {id === "approvals" && pending > 0 && <span className="cx-count">{pending}</span>}
          </a>
        ))}
      </nav>
      <div className="cx-tools">
        <LanguageSwitch />
        <Account user={user} extra={extra} />
      </div>
      <main className="cx-main">{children}</main>
    </div>
  );
}

export function PageHead({ title, sub, actions }: { title: string; sub?: string; actions?: ReactNode }) {
  return (
    <div className="cx-head">
      <div><h1>{title}</h1>{sub && <div className="cx-sub">{sub}</div>}</div>
      {actions}
    </div>
  );
}

export function Button({ variant, size, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "danger"; size?: "sm" }) {
  return <button type="button" className="cx-btn" data-variant={variant} data-size={size} {...p} />;
}

export function Badge({ tone, children }: { tone?: "agent" | "human" | "ok" | "risk"; children: ReactNode }) {
  return <span className="cx-badge" data-tone={tone}>{children}</span>;
}

export function Avatar({ name, agent }: { name: string; agent?: boolean }) {
  const label = agent ? text("Agente", "Agent") : (name.trim() || text("sem nome", "no name"));
  return (
    <span className="cx-avatar" data-agent={agent ? "" : undefined} role="img" aria-label={label}>
      {agent ? "IA" : initials(name)}
    </span>
  );
}

export function Money({ cents, currency }: { cents: number; currency?: string }) {
  return <span className="cx-num">{money(cents, currency)}</span>;
}

function keepOffCard(e: { stopPropagation: () => void }) {
  e.stopPropagation();
}

/** One deal card. D1 passes the whole move control; it is not spread onto the row. */
export function DealCard({
  deal, ownerName, age, dragging, onOpen, moveControl,
  stages: _stages, onMove: _onMove, ...rest
}: {
  deal: Deal; ownerName?: string; age?: string; dragging?: boolean; onOpen?: (d: Deal) => void;
  moveControl?: ReactNode;
  /** Ignored. D1 supplies `moveControl` instead of a permanent menu. */
  stages?: { id: number; name: string }[];
  onMove?: (d: Deal, stageId: number) => void;
} & Record<string, unknown>) {
  const late = isLate(deal.next_task_due_at);
  return (
    <li className="cx-deal" data-dragging={dragging ? "" : undefined} data-pending={deal.pending_proposals > 0 ? "true" : undefined}
        tabIndex={0} onClick={() => onOpen?.(deal)} onKeyDown={(e) => {
          if (e.target !== e.currentTarget || (e.key !== "Enter" && e.key !== " ")) return;
          e.preventDefault();
          onOpen?.(deal);
        }}
        aria-keyshortcuts="Enter Space" {...rest}>
      <div className="cx-deal-top">
        <h3>{deal.contact.name}</h3>
        {moveControl && (
          <div className="cx-move" onClick={keepOffCard} onKeyDown={keepOffCard} onPointerDown={keepOffCard}>{moveControl}</div>
        )}
      </div>
      <div className="cx-deal-meta"><span>{deal.title}</span><strong><Money cents={deal.value_cents} currency={deal.currency} /></strong></div>
      {age && <div className="cx-age">{age}</div>}
      <div className="cx-deal-foot">
        <span className="cx-due" data-late={late ? "" : undefined}>{dueLabel(deal.next_task_due_at)}</span>
        {deal.pending_proposals > 0 && (
          <Badge tone="agent">{text(`${deal.pending_proposals} para aprovar`, `${deal.pending_proposals} to approve`)}</Badge>
        )}
        {ownerName ? <Avatar name={ownerName} /> : <Badge>{text("sem dono", "no owner")}</Badge>}
      </div>
    </li>
  );
}

/** A stage column. `renderDeal` lets D1 swap in the draggable wrapper. */
export function Column({ stage, renderDeal }: { stage: StageColumn; renderDeal?: (d: Deal) => ReactNode }) {
  useLanguage();
  return (
    <section className="cx-col" data-kind={stage.kind} aria-labelledby={`st-${stage.id}`}>
      <header>
        <h2 id={`st-${stage.id}`}>{stageName(stage.key, stage.name)} <Badge>{stage.deals.length}</Badge></h2>
        <span className="cx-col-total cx-num">{money(stage.total_cents)}</span>
      </header>
      <ol>
        {stage.deals.length === 0 && <li className="cx-empty">{text("Nenhum negócio aqui", "No deals here")}</li>}
        {stage.deals.map((d) => <Fragment key={d.id}>{renderDeal ? renderDeal(d) : <DealCard deal={d} />}</Fragment>)}
      </ol>
    </section>
  );
}

function SourceSeal({ sources }: { sources: Message["sources"] }) {
  const [open, setOpen] = useState(false);
  const title = sources.map((s) => s.document_title).filter(Boolean).join(", ");
  return (
    <div className="cx-sources">
      <button type="button" className="cx-source-seal" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        {text("Fontes", "Sources")}{title ? ` · ${title}` : ""}
      </button>
      {open && sources.map((s) => <q key={s.chunk_id}>{s.quote}</q>)}
    </div>
  );
}

export function Bubble({ m }: { m: Message }) {
  return (
    <div className="cx-bubble" data-author={m.author} data-status={m.status}>
      {m.author === "agent" && <Badge tone="agent">{text("Agente", "Agent")}</Badge>}
      <div>{m.body}</div>
      {m.sources.length > 0 && <SourceSeal sources={m.sources} />}
      {m.status === "failed" && <span className="cx-bubble-error" role="alert">{text("Não enviada", "Not sent")}</span>}
      <time dateTime={m.created_at}>{timeShort(m.created_at)}</time>
    </div>
  );
}

/** Evidence block: the customer's exact words, highlighted inside the full message. */
export function Proof({ quote, body }: { quote: string; body: string }) {
  const i = quote ? body.indexOf(quote) : -1;
  return (
    <blockquote className="cx-proof">
      <footer>{text("Trecho da mensagem do cliente", "Excerpt from the customer's message")}</footer>
      {i < 0 ? body : <>{body.slice(0, i)}<mark>{quote}</mark>{body.slice(i + quote.length)}</>}
    </blockquote>
  );
}

const PROPOSAL_STATE = {
  approved: ["Aprovada", "Approved", "ok"],
  rejected: ["Recusada", "Rejected", "risk"],
  expired: ["Expirada: o negócio mudou", "Expired: the deal changed", ""],
} as const;

/** `onUndo` is for an approved proposal whose event can still be undone (`can_undo`). */
export function ProposalCard({ p, describe, onApprove, onReject, onUndo }: {
  p: Proposal; describe: (side: Record<string, number>) => string;
  onApprove?: () => void; onReject?: () => void; onUndo?: () => void;
}) {
  useLanguage();
  const done = p.status === "pending" ? undefined : PROPOSAL_STATE[p.status as keyof typeof PROPOSAL_STATE];
  return (
    <article className="cx-proposal" data-status={p.status} aria-label={text(`Proposta para ${p.deal.contact.name}`, `Proposal for ${p.deal.contact.name}`)}>
      <h3>
        {p.deal.contact.name}{" "}
        {done ? <Badge tone={done[2] === "ok" || done[2] === "risk" ? done[2] : undefined}>{text(done[0], done[1])}</Badge> : <Badge tone="agent">{text("Agente sugere", "Agent suggests")}</Badge>}
      </h3>
      <div className="cx-diff"><div>{describe(p.before)}</div><span aria-hidden="true">→</span><div>{describe(p.after)}</div></div>
      <Proof quote={p.evidence.quote} body={p.evidence.body} />
      {p.status === "pending" && (
        <div className="cx-actions">
          <Button variant="danger" onClick={onReject}>{text("Recusar", "Reject")}</Button>
          <Button variant="primary" onClick={onApprove}>{text("Aprovar", "Approve")}</Button>
        </div>
      )}
      {p.status === "approved" && onUndo && <div className="cx-actions"><Button onClick={onUndo}>{text("Desfazer", "Undo")}</Button></div>}
    </article>
  );
}

export function Skeleton({ label }: { label?: string }) {
  const name = label ?? text("Carregando", "Loading");
  return <span className="cx-skeleton" role="status" aria-label={name} />;
}

/** Screen-level message. risk: error or 409 conflict; warn: opted out or recorded LLM reply. */
export function Notice({ tone, action, children }: { tone?: "risk" | "warn"; action?: ReactNode; children: ReactNode }) {
  return (
    <div className="cx-notice" data-tone={tone} role={tone === "risk" ? "alert" : "status"}>
      <span>{children}</span>{action}
    </div>
  );
}
