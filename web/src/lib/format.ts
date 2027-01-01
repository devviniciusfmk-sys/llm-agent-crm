import { text } from "./i18n.js";

export const money = (cents: number, currency = "BRL") =>
  new Intl.NumberFormat(text("pt-BR", "en-US"), { style: "currency", currency, minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(cents / 100);

// Skips "(...)" tags such as (DEMO) and anything that does not start with a letter.
export const initials = (name: string) =>
  name.normalize("NFC").replace(/\([^()]*\)/g, " ").split(/\s+/).filter((w) => /^\p{L}/u.test(w)).slice(0, 2).map((w) => [...w][0]!.toUpperCase()).join("");

export const timeShort = (iso: string) =>
  new Intl.DateTimeFormat(text("pt-BR", "en-US"), { hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo" }).format(new Date(iso));

export const isLate = (iso: string | null, now = Date.now()) => !!iso && new Date(iso).getTime() < now;

export const dueLabel = (iso: string | null, now = Date.now()) => {
  if (!iso) return text("sem tarefa", "no task");
  const ms = new Date(iso).getTime() - now;
  const h = Math.round(ms / 3.6e6);
  const days = Math.round(Math.abs(h) / 24);
  if (h === 0) return ms < 0 ? text("atrasada há menos de 1 h", "overdue by less than 1 h") : text("em menos de 1 h", "in less than 1 h");
  if (h < -24) return text(`atrasada ${days} d`, `${days} d overdue`);
  if (h < 0) return text(`atrasada ${-h} h`, `${-h} h overdue`);
  return h < 24 ? text(`em ${h} h`, `in ${h} h`) : text(`em ${days} d`, `in ${days} d`);
};

export const STAGE_PT: Record<string, string> = {
  new: "Novo", qualifying: "Qualificando", proposal: "Proposta", negotiation: "Negociação", won: "Ganho", lost: "Perdido",
};
export const FIELD_PT: Record<string, string> = { stage_id: "Etapa", value_cents: "Valor", owner_id: "Responsável" };
