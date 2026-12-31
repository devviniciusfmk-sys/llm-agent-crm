// Shared PT/EN for the CRM screens. Portuguese is the default.
// Switching updates `lang` and fires `crm:languagechange`. It does not reload.

const KEY = "crm-language";

const STAGES = {
  new: ["Novo", "New"],
  qualifying: ["Qualificando", "Qualifying"],
  proposal: ["Proposta", "Proposal"],
  negotiation: ["Negociação", "Negotiation"],
  won: ["Ganho", "Won"],
  lost: ["Perdido", "Lost"],
};

let current = "pt";

function stored() {
  try {
    const value = globalThis.localStorage?.getItem(KEY);
    if (value === "pt" || value === "en") return value;
  } catch {
    /* private mode or no storage */
  }
  return "pt";
}

function apply(lang, notify) {
  current = lang;
  try {
    globalThis.localStorage?.setItem(KEY, lang);
  } catch {
    /* keep the choice for this view even if it cannot be stored */
  }
  if (typeof document !== "undefined" && document.documentElement) {
    document.documentElement.lang = lang === "en" ? "en" : "pt-BR";
  }
  if (notify && typeof window !== "undefined" && typeof window.dispatchEvent === "function") {
    window.dispatchEvent(new CustomEvent("crm:languagechange", { detail: { language: lang } }));
  }
}

export function initLanguage() {
  apply(stored(), false);
}

export function getLanguage() {
  return current === "en" ? "en" : "pt";
}

export function setLanguage(lang) {
  if (lang !== "pt" && lang !== "en" || lang === getLanguage()) return;
  apply(lang, true);
}

export function text(pt, en) {
  return getLanguage() === "en" ? en : pt;
}

export function stageName(key, fallback) {
  const pair = STAGES[key];
  if (!pair) return fallback == null ? "" : String(fallback);
  return getLanguage() === "en" ? pair[1] : pair[0];
}

initLanguage();
