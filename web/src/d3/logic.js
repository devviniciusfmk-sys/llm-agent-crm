// Text and rules of the D3 screens, without DOM.
export const STAGE_PT = {
  new: "Novo", qualifying: "Qualificando", proposal: "Proposta", negotiation: "Negociação", won: "Ganho", lost: "Perdido",
};

export const money = (cents, currency = "BRL") =>
  new Intl.NumberFormat("pt-BR", { style: "currency", currency }).format(cents / 100);

export const dateTime = (iso) =>
  new Intl.DateTimeFormat("pt-BR", {
    day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo",
  }).format(new Date(iso));

/** Names for stage and user ids, from GET /api/board. */
export function lookup(board) {
  const stages = new Map(board.stages.map((s) => [s.id, STAGE_PT[s.key] ?? s.name]));
  const users = new Map(board.users.map((u) => [u.id, u.name]));
  return {
    stage: (id) => stages.get(id) ?? `etapa ${id}`,
    user: (id) => (id == null ? "sem dono" : users.get(id) ?? `pessoa ${id}`),
  };
}

/** One side of a proposal or event, e.g. {stage_id: 3} -> "Etapa: Proposta". */
export function describeSide(side, names, currency) {
  if (!side) return "";
  const parts = [];
  if ("stage_id" in side) parts.push(`Etapa: ${names.stage(side.stage_id)}`);
  if ("value_cents" in side) parts.push(`Valor: ${money(side.value_cents, currency)}`);
  if ("owner_id" in side) parts.push(`Responsável: ${names.user(side.owner_id)}`);
  if ("title" in side) parts.push(`Título: ${side.title}`);
  return parts.join(" · ");
}

const ACTION_PT = {
  created: "Negócio criado", move_stage: "Etapa alterada", reordered: "Posição na coluna alterada",
  set_value: "Valor alterado", set_owner: "Responsável alterado", edited: "Dados editados",
  archived: "Negócio tirado do quadro",
};

export function describeEvent(event, names, currency) {
  const title = (event.undoes_event_id != null ? "Desfeito: " : "") + (ACTION_PT[event.action] ?? event.action);
  const who = event.actor === "agent" ? "Agente" : event.actor === "system" ? "Sistema" : event.user_name || "Pessoa";
  let detail = "";
  if (event.action === "created") detail = describeSide(event.after, names, currency);
  else if (["move_stage", "set_value", "set_owner", "edited"].includes(event.action)) {
    detail = `${describeSide(event.before, names, currency)} → ${describeSide(event.after, names, currency)}`;
  }
  return { title, who, detail, approved: event.proposal_id != null };
}

/** The event written by an approval, and whether it was already undone. */
export function approvalEvent(events, proposalId) {
  const event = events.find((e) => e.proposal_id === proposalId);
  if (!event) return { event: null, undone: false };
  return { event, undone: events.some((e) => e.undoes_event_id === event.id) };
}

export function errorText(err) {
  const known = {
    bad_credentials: "E-mail ou senha incorretos.",
    too_many_attempts: "Muitas tentativas. Espere 15 minutos.",
    expired: "Proposta expirada: o negócio mudou depois dela.",
    already_decided: "Essa proposta já foi decidida por outra pessoa.",
    not_last_event: "Só a última mudança pode ser desfeita. A tela foi atualizada.",
    not_undoable: "Essa mudança não pode ser desfeita.",
    stale_version: "Outra pessoa mudou este negócio antes. A tela foi atualizada.",
    invalid_request: "Confira os campos.",
    bad_csrf: "A sessão mudou. Tente de novo.",
  };
  if (known[err?.code]) return known[err.code];
  if (err?.status === 404) return "Não encontrado, ou você não tem acesso.";
  return "Não deu certo. Tente de novo.";
}

export const percent = (ratio) =>
  ratio == null ? "sem dados" : new Intl.NumberFormat("pt-BR", { style: "percent", maximumFractionDigits: 0 }).format(ratio);

export function duration(seconds) {
  if (seconds == null) return "sem dados";
  if (seconds < 60) return `${Math.round(seconds)} s`;
  const min = Math.round(seconds / 60);
  if (min < 60) return `${min} min`;
  return min % 60 ? `${Math.floor(min / 60)} h ${min % 60} min` : `${min / 60} h`;
}

export const days = (n) =>
  `${new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 }).format(n)} ${n === 1 ? "dia" : "dias"}`;

export function dealIdFrom(search) {
  const raw = new URLSearchParams(search).get("id");
  return raw && /^[1-9]\d{0,15}$/.test(raw) ? Number(raw) : null;
}

/** datetime-local value -> UTC ISO, or null when empty or invalid. */
export function toIso(local) {
  const d = new Date(local);
  return local && !Number.isNaN(d.getTime()) ? d.toISOString() : null;
}
