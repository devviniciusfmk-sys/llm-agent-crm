import type { Conversation, Deal, StageColumn } from "../lib/types";

export type KeyboardState =
  | { readonly mode: "idle" }
  | { mode: "lifted"; dealId: number; stageId: number; index: number };
export type KeyboardAction =
  | { type: "cancel" }
  | { type: "drop"; dealId: number; stageId: number; index: number };
export const idle: KeyboardState;
export function keyboard(state: KeyboardState, key: string, stages: StageColumn[], dealId: number):
  { state: KeyboardState; action: KeyboardAction | null; say?: string };
export function findDeal(stages: StageColumn[], dealId: number): { stage: StageColumn; index: number; deal: Deal } | null;
export function neighbours(stages: StageColumn[], dealId: number, stageId: number, index: number):
  { above_id: number | null; below_id: number | null };
export function applyMove(stages: StageColumn[], dealId: number, stageId: number, index: number): StageColumn[];
export function isNoop(stages: StageColumn[], dealId: number, stageId: number, index: number): boolean;
export function replaceDeal(stages: StageColumn[], deal: Deal): StageColumn[];
export function localizeStages(stages: StageColumn[], names: Record<string, string>): StageColumn[];
export function stageAge(enteredAt: string, now?: number): string;
export function slotFromY(midYs: number[], y: number): number;
export function columnFromX(rects: { left: number; right: number }[], x: number): number;
export function explain(err: unknown): { refresh: boolean; text: string };
export function cardDeal(deal: Deal): Deal;
export type BoardFilter = "open" | "won" | "lost";
export function stagesForFilter(stages: StageColumn[], filter: BoardFilter): StageColumn[];
export function dealsIn(stages: StageColumn[]): number;
export function shownDeals(deals: Deal[], limit: number, expanded: boolean): { deals: Deal[]; hidden: number };
export function normalizeSearch(value: unknown): string;
export function needsAttention(deal: Deal, chat: Conversation | null, now?: number): boolean;
export function matchDeal(deal: Deal, options?: {
  query?: string; ownerId?: number | null; attention?: boolean; chat?: Conversation | null; now?: number;
}): boolean;
export function filterStages(stages: StageColumn[], options?: {
  query?: string; ownerId?: number | null; attention?: boolean; now?: number;
}, chatsById?: Map<number, Conversation>): StageColumn[];
