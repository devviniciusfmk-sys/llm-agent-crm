import { Fragment, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import type { Deal, Message, Proposal, StageColumn } from "../lib/types";
import { dueLabel, isLate, money, timeShort } from "../lib/format";
import { stageName, text } from "../lib/i18n.js";
import { Avatar, Icon, useLanguage } from "./identity";

export { Avatar, Brand, LanguageSwitch, useLanguage } from "./identity";
export { Shell, type ShellSection } from "./shell";

export function PageHead({ title, sub, actions }: { title: string; sub?: string; actions?: ReactNode }) {
  return (
    <div className="cx-head">
      <div><h1>{title}</h1>{sub && <div className="cx-sub">{sub}</div>}</div>
      {actions}
    </div>
  );
}

export function Button({ variant, size, className, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "danger"; size?: "sm" }) {
  return <button type="button" className={["cx-btn", className].filter(Boolean).join(" ")} data-variant={variant} data-size={size} {...p} />;
}

export function Badge({ tone, children }: { tone?: "agent" | "human" | "ok" | "risk"; children: ReactNode }) {
  return <span className="cx-badge" data-tone={tone}>{children}</span>;
}

export function Money({ cents, currency }: { cents: number; currency?: string }) {
  return <span className="cx-num">{money(cents, currency)}</span>;
}

function keepOffCard(e: { stopPropagation: () => void }) {
  e.stopPropagation();
}

/** One deal card. D1 passes the whole move control; it is not spread onto the row. */
export function DealCard({
  deal, ownerName, age, dragging, onOpen, moveControl, lastMessage,
  stages: _stages, onMove: _onMove, ...rest
}: {
  deal: Deal; ownerName?: string; age?: string; dragging?: boolean; onOpen?: (d: Deal) => void;
  moveControl?: ReactNode; lastMessage?: string;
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
        <h3 className="cx-card-person"><span aria-hidden="true"><Avatar name={deal.contact.name} /></span><span>{deal.contact.name}</span></h3>
        {moveControl && (
          <div className="cx-move" onClick={keepOffCard} onKeyDown={keepOffCard} onPointerDown={keepOffCard}>{moveControl}</div>
        )}
      </div>
      <div className="cx-deal-meta"><span>{deal.title}</span><strong><Money cents={deal.value_cents} currency={deal.currency} /></strong></div>
      {age && <div className="cx-age">{age}</div>}
      {lastMessage && <div className="cx-card-preview"><Icon d="M4 4h16v12H9l-5 4Z" size={14} /><span>{lastMessage}</span></div>}
      <div className="cx-deal-foot">
        <span className="cx-due" data-late={late ? "" : undefined}>{dueLabel(deal.next_task_due_at)}</span>
        {deal.pending_proposals > 0 && (
          <Badge tone="agent">{text(`${deal.pending_proposals} para aprovar`, `${deal.pending_proposals} to approve`)}</Badge>
        )}
        {ownerName ? <span className="cx-card-owner"><span aria-hidden="true"><Avatar name={ownerName} /></span>{ownerName}</span>
          : <Badge>{text("Sem responsável", "Unassigned")}</Badge>}
      </div>
    </li>
  );
}

/** A stage column. `renderDeal` lets D1 swap in the draggable wrapper. */
export function Column({ stage, renderDeal }: { stage: StageColumn; renderDeal?: (d: Deal) => ReactNode }) {
  useLanguage();
  return (
    <section className="cx-col" data-kind={stage.kind} data-stage={stage.key} aria-labelledby={`st-${stage.id}`}>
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
