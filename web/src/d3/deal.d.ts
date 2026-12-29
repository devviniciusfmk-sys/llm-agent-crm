import type { Api } from "./api";
export function mountDeal(root: HTMLElement, api: Api, options?: { id?: number | null }): { destroy(): void };
