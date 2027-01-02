import type { Api } from "./api";
export function mountLogin(
  root: HTMLElement,
  api: Api,
  options?: { go?: (path: string) => void; homePath?: string },
): { destroy(): void };
