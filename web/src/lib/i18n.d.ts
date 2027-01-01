export const STAGES: Readonly<Record<string, string>>;
export function initLanguage(): void;
export function getLanguage(): "en";
export function setLanguage(lang: "pt" | "en"): void;
export function text(pt: string, en: string): string;
export function stageName(key: string, fallback?: string): string;
