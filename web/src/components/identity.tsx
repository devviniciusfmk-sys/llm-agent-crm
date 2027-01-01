import { initials } from "../lib/format";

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

export function Avatar({ name, agent }: { name: string; agent?: boolean }) {
  const label = agent ? "Agent" : (name.trim() || "no name");
  const letters = initials(name);
  const palette = ((letters.codePointAt(0) ?? 0) + (letters.codePointAt(1) ?? 0)) % 4;
  return (
    <span className="cx-avatar" data-palette={palette} data-agent={agent ? "" : undefined} role="img" aria-label={label}>
      {agent ? "AI" : letters}
    </span>
  );
}
