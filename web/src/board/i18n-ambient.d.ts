declare module "../lib/i18n.js" {
  export function initLanguage(): void;
  export function getLanguage(): "en";
  export function setLanguage(lang: "pt" | "en"): void;
  export function stageName(key: string, fallback?: string): string;
}
