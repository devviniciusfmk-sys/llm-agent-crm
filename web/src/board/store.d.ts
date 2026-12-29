import type { StageColumn, User } from "../lib/types";
import type { BoardApi } from "./api";

export interface BoardState {
  status: "loading" | "ready" | "error" | "signed-out";
  stages: StageColumn[];
  users: User[];
  /** Deals with a move in flight. */
  pending: Set<number>;
  alert: string;
  announce: string;
}
export interface BoardStore {
  getState(): BoardState;
  subscribe(listener: () => void): () => void;
  refresh(): Promise<void>;
  retry(): Promise<void>;
  say(text: string): void;
  move(dealId: number, stageId: number, index: number): Promise<void>;
}
export function createBoardStore(api: BoardApi, options?: { stageNames?: Record<string, string> }): BoardStore;
