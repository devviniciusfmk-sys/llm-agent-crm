import type { Conversation, Deal, StageColumn, User } from "../lib/types";

export class ApiError extends Error {
  constructor(status: number, code: string, message?: string, current?: Deal);
  status: number;
  code: string;
  current?: Deal;
}
export interface MoveBody { stage_id: number; version: number; above_id: number | null; below_id: number | null }
export interface BoardApi {
  board(): Promise<{ stages: StageColumn[]; users: User[] }>;
  listConversations?(): Promise<Conversation[]>;
  createDeal?(body: { contact_id: number; title: string; value_cents: number }): Promise<Deal>;
  moveDeal(id: number, body: MoveBody): Promise<Deal>;
  subscribe(onChange: () => void): () => void;
}
export function createApi(options?: { base?: string }): BoardApi;
