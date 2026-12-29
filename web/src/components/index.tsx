import { Fragment, type ReactNode, type ButtonHTMLAttributes } from "react";
import type { Deal, Message, Proposal, StageColumn } from "../lib/types";
import { dueLabel, initials, isLate, money, timeShort, STAGE_PT } from "../lib/format";

/** Layout shell: side nav (bottom bar at <=760px) + main. `current` marks the active link. */
export function Shell({ current, extra, children }: {
  current?: "board" | "chats" | "approvals"; extra?: ReactNode; children: ReactNode;
}) {
  const link = (id: string, href: string, label: string) => (
    <a href={href} aria-current={current === id ? "page" : undefined}>{label}</a>
  );
  return (
    <div className="cx-shell">
      <nav className="cx-nav" aria-label="Principal">
        <div className="cx-brand">Sol do Pampa<span className="cx-demo">DEMO</span><small>CRM</small></div>
        {link("board", "/", "Quadro")}
        {link("chats", "/conversas", "Conversas")}
        {link("approvals", "/aprovacoes", "Aprovações")}
        {extra && <div className="cx-nav-extra">{extra}</div>}
      </nav>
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
  return <span className="cx-avatar" data-agent={agent ? "" : undefined} aria-hidden="true">{agent ? "IA" : initials(name)}</span>;
}

export function Money({ cents, currency }: { cents: number; currency?: string }) {
  return <span className="cx-num">{money(cents, currency)}</span>;
}

/** One deal card. D1 wraps this in a sortable item and passes `dragging`/`dragProps`. */
export function DealCard({ deal, ownerName, age, dragging, onOpen, stages, onMove, ...rest }: {
  deal: Deal; ownerName?: string; age?: string; dragging?: boolean; onOpen?: (d: Deal) => void;
  /** With both set, the card shows the "Mover para" menu. */
  stages?: { id: number; name: string }[]; onMove?: (d: Deal, stageId: number) => void;
} & Record<string, unknown>) {
  const late = isLate(deal.next_task_due_at);
  return (
    <li className="cx-deal" data-dragging={dragging ? "" : undefined} data-pending={deal.pending_proposals > 0}
        tabIndex={0} onClick={() => onOpen?.(deal)} onKeyDown={(e) => {
          if (e.target !== e.currentTarget || (e.key !== "Enter" && e.key !== " ")) return;
          e.preventDefault();
          onOpen?.(deal);
        }}
        aria-keyshortcuts="Enter Space" {...rest}>
      <h3>{deal.contact.name}</h3>
      <div className="cx-deal-meta"><span>{deal.title}</span><strong><Money cents={deal.value_cents} currency={deal.currency} /></strong></div>
      {age && <div className="cx-age">{age}</div>}
      <div className="cx-deal-foot">
        {deal.pending_proposals > 0 && <Badge tone="agent">{deal.pending_proposals} para aprovar</Badge>}
        <span className="cx-due" data-late={late ? "" : undefined}>{dueLabel(deal.next_task_due_at)}</span>
        {ownerName ? <Avatar name={ownerName} /> : <Badge>sem dono</Badge>}
      </div>
      {stages && onMove && (
        // Events stop here so the menu never opens the card or starts a drag.
        <label className="cx-move" onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}
               onPointerDown={(e) => e.stopPropagation()}>
          Mover para
          <select value={deal.stage_id} onChange={(e) => onMove(deal, Number(e.target.value))}>
            {stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </label>
      )}
    </li>
  );
}

/** A stage column. `renderDeal` lets D1 swap in the draggable wrapper. */
export function Column({ stage, renderDeal }: { stage: StageColumn; renderDeal?: (d: Deal) => ReactNode }) {
  return (
    <section className="cx-col" data-kind={stage.kind} aria-labelledby={`st-${stage.id}`}>
      <header>
        <h2 id={`st-${stage.id}`}>{STAGE_PT[stage.key] ?? stage.name} <Badge>{stage.deals.length}</Badge></h2>
        <span className="cx-col-total cx-num">{money(stage.total_cents)}</span>
      </header>
      <ol>
        {stage.deals.length === 0 && <li className="cx-empty">Nenhum negócio aqui</li>}
        {stage.deals.map((d) => <Fragment key={d.id}>{renderDeal ? renderDeal(d) : <DealCard deal={d} />}</Fragment>)}
      </ol>
    </section>
  );
}

export function Bubble({ m }: { m: Message }) {
  return (
    <div className="cx-bubble" data-author={m.author} data-status={m.status}>
      {m.author === "agent" && <Badge tone="agent">Agente</Badge>}
      <div>{m.body}</div>
      {m.sources.length > 0 && (
        <div className="cx-sources"><strong>Fontes</strong>
          {m.sources.map((s) => <q key={s.chunk_id}>{s.document_title}: {s.quote}</q>)}
        </div>
      )}
      {m.status === "failed" && <span className="cx-bubble-error" role="alert">Não enviada</span>}
      <time dateTime={m.created_at}>{timeShort(m.created_at)}</time>
    </div>
  );
}

/** Evidence block: the customer's exact words, highlighted inside the full message. */
export function Proof({ quote, body }: { quote: string; body: string }) {
  const i = body.indexOf(quote);
  return (
    <blockquote className="cx-proof">
      {i < 0 ? body : <>{body.slice(0, i)}<mark>{quote}</mark>{body.slice(i + quote.length)}</>}
      <footer>Trecho da mensagem do cliente</footer>
    </blockquote>
  );
}

const PROPOSAL_STATE = {
  approved: { tone: "ok", label: "Aprovada" },
  rejected: { tone: "risk", label: "Recusada" },
  expired: { tone: undefined, label: "Expirada: o negócio mudou" },
} as const;

/** `onUndo` is for an approved proposal whose event can still be undone (`can_undo`). */
export function ProposalCard({ p, describe, onApprove, onReject, onUndo }: {
  p: Proposal; describe: (side: Record<string, number>) => string;
  onApprove?: () => void; onReject?: () => void; onUndo?: () => void;
}) {
  const done = p.status === "pending" ? undefined : PROPOSAL_STATE[p.status as keyof typeof PROPOSAL_STATE];
  return (
    <article className="cx-proposal" data-status={p.status} aria-label={`Proposta para ${p.deal.contact.name}`}>
      <h3>{p.deal.contact.name} {done ? <Badge tone={done.tone}>{done.label}</Badge> : <Badge tone="agent">Agente sugere</Badge>}</h3>
      <div className="cx-diff"><div>{describe(p.before)}</div><span aria-hidden="true">→</span><div>{describe(p.after)}</div></div>
      <Proof quote={p.evidence.quote} body={p.evidence.body} />
      {p.status === "pending" && (
        <div className="cx-actions">
          <Button variant="primary" onClick={onApprove}>Aprovar</Button>
          <Button variant="danger" onClick={onReject}>Recusar</Button>
        </div>
      )}
      {p.status === "approved" && onUndo && <div className="cx-actions"><Button onClick={onUndo}>Desfazer</Button></div>}
    </article>
  );
}

export function Skeleton({ label = "Carregando" }: { label?: string }) {
  return <span className="cx-skeleton" role="status" aria-label={label} />;
}

/** Screen-level message. risk: error or 409 conflict; warn: opted out or recorded LLM reply. */
export function Notice({ tone, action, children }: { tone?: "risk" | "warn"; action?: ReactNode; children: ReactNode }) {
  return (
    <div className="cx-notice" data-tone={tone} role={tone === "risk" ? "alert" : "status"}>
      <span>{children}</span>{action}
    </div>
  );
}
