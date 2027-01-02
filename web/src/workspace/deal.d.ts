import type { Api } from "./api";
export function mountDeal(root: HTMLElement, api: Api, options?: { id?: number | null; tab?: string | null; now?: () => number }): { destroy(): void };
