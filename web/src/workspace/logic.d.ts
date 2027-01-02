import type { DealEvent } from "../demo/api";
import type { StageColumn, User } from "../lib/types";

export function dealIdFrom(search: string): number | null;
export function lookup(board: { stages: StageColumn[]; users: User[] }): { stage(id: number): string; user(id: number | null): string };
export function describeEvent(event: DealEvent, names: ReturnType<typeof lookup>, currency: string): { title: string; detail: string; who: string; approved: boolean };
export function queueChange(before: object, after: object, names: ReturnType<typeof lookup>, currency: string): string;
