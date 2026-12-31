// Shared PT/EN for the CRM screens.
// An explicit choice wins. Otherwise pt and pt-* follow the browser, and every other language opens in English.
// Switching updates `lang` and fires `crm:languagechange`. It does not reload.

const KEY = "crm-language";
const CHOSEN = "crm-language-chosen";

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
    if (globalThis.localStorage?.getItem(CHOSEN) !== "1") return null;
    const value = globalThis.localStorage?.getItem(KEY);
    if (value === "pt" || value === "en") return value;
  } catch {
    /* private mode or no storage */
  }
  return null;
}

function languageFromList(tags) {
  const list = Array.isArray(tags) ? tags : [];
  const first = list.find((tag) => typeof tag === "string" && tag.trim());
  if (!first) return "pt";
  const tag = first.toLowerCase();
  return tag === "pt" || tag.startsWith("pt-") ? "pt" : "en";
}

function browserLanguage() {
  try {
    const nav = globalThis.navigator;
    if (!nav) return "pt";
    const tags = Array.isArray(nav.languages) && nav.languages.length ? nav.languages : [nav.language];
    return languageFromList(tags);
  } catch {
    return "pt";
  }
}

function apply(lang, notify, persist) {
  current = lang === "en" ? "en" : "pt";
  if (persist) {
    try {
      globalThis.localStorage?.setItem(KEY, current);
      globalThis.localStorage?.setItem(CHOSEN, "1");
    } catch {
      /* keep the choice for this view even if it cannot be stored */
    }
  }
  if (typeof document !== "undefined" && document.documentElement) {
    document.documentElement.lang = current === "en" ? "en" : "pt-BR";
  }
  if (notify && typeof window !== "undefined" && typeof window.dispatchEvent === "function") {
    window.dispatchEvent(new CustomEvent("crm:languagechange", { detail: { language: current } }));
  }
}

export function initLanguage() {
  apply(stored() ?? browserLanguage(), false, false);
}

export function getLanguage() {
  return current === "en" ? "en" : "pt";
}

export function setLanguage(lang) {
  if (lang !== "pt" && lang !== "en" || lang === getLanguage()) return;
  apply(lang, true, true);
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
