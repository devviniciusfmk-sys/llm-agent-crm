import { useSyncExternalStore } from "react";
import { initials } from "../lib/format";
import { getLanguage, setLanguage, text } from "../lib/i18n.js";

function subscribeLanguage(update: () => void) {
  window.addEventListener("crm:languagechange", update);
  return () => window.removeEventListener("crm:languagechange", update);
}

export function useLanguage() {
  return useSyncExternalStore(subscribeLanguage, getLanguage);
}

export function Brand() {
  return (
    <span className="cx-brand">
      <img src={`${import.meta.env.BASE_URL}ambern.svg`} width="32" height="27" alt="" />
      <span>Ambern CRM</span>
    </span>
  );
}

export function Icon({ d, size = 18 }: { d: string; size?: number }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden="true" focusable="false"
      fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      <path d={d} />
    </svg>
  );
}

export function LanguageSwitch() {
  const language = useLanguage();
  return (
    <label className="cx-language">
      <Icon d="M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM3 12h18M12 3c5 5 5 13 0 18-5-5-5-13 0-18Z" />
      <span className="cx-sr">{text("Idioma", "Language")}</span>
      <select value={language} onChange={(e) => setLanguage(e.target.value === "pt" ? "pt" : "en")}>
        <option lang="pt-BR" value="pt">Português</option>
        <option lang="en" value="en">English</option>
      </select>
    </label>
  );
}

export function Avatar({ name, agent }: { name: string; agent?: boolean }) {
  const label = agent ? text("Agente", "Agent") : (name.trim() || text("sem nome", "no name"));
  const letters = initials(name);
  const palette = ((letters.codePointAt(0) ?? 0) + (letters.codePointAt(1) ?? 0)) % 4;
  return (
    <span className="cx-avatar" data-palette={palette} data-agent={agent ? "" : undefined} role="img" aria-label={label}>
      {agent ? text("IA", "AI") : letters}
    </span>
  );
}

