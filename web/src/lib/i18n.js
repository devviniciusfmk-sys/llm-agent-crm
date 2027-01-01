export const STAGES = Object.freeze({
  new: "New", qualifying: "Qualifying", proposal: "Proposal",
  negotiation: "Negotiation", won: "Won", lost: "Lost",
});

export function initLanguage() {
  if (typeof document !== "undefined") document.documentElement.lang = "en";
}

export function getLanguage() {
  return "en";
}

// Older clients still call this when restoring a saved preference.
export function setLanguage() {}

export function text(_pt, en) {
  return en;
}

export function stageName(key, fallback) {
  return Object.hasOwn(STAGES, key) ? STAGES[key] : String(fallback ?? "");
}

initLanguage();
