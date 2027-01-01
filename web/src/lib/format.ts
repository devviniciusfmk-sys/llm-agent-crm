export { money, timeShort } from "./display-format.js";

// Skips "(...)" tags such as (DEMO) and anything that does not start with a letter.
export const initials = (name: string) =>
  name.normalize("NFC").replace(/\([^()]*\)/g, " ").split(/\s+/).filter((w) => /^\p{L}/u.test(w)).slice(0, 2).map((w) => [...w][0]!.toUpperCase()).join("");

export const isLate = (iso: string | null, now = Date.now()) => !!iso && new Date(iso).getTime() < now;

export const dueLabel = (iso: string | null, now = Date.now()) => {
  if (!iso) return "no task";
  const ms = new Date(iso).getTime() - now;
  const h = Math.round(ms / 3.6e6);
  const days = Math.round(Math.abs(h) / 24);
  if (h === 0) return ms < 0 ? "overdue by less than 1 h" : "in less than 1 h";
  if (h < -24) return `${days} d overdue`;
  if (h < 0) return `${-h} h overdue`;
  return h < 24 ? `in ${h} h` : `in ${days} d`;
};

export { STAGES as STAGE_PT } from "./i18n.js";
export const FIELD_PT: Record<string, string> = { stage_id: "Stage", value_cents: "Value", owner_id: "Owner" };
