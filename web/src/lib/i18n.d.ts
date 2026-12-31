export function initLanguage(): void;
export function getLanguage(): "pt" | "en";
export function setLanguage(lang: "pt" | "en"): void;
export function text(pt: string, en: string): string;
export function stageName(key: string, fallback?: string): string;
