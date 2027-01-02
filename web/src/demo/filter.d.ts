import type { BoardApi } from "../board/api";
import type { Conversation } from "../lib/types";
type Board = Awaited<ReturnType<BoardApi["board"]>>;
export function filterBoard(board: Board, filters?: { query?: string; ownerId?: number | null; attention?: boolean },
  conversations?: Conversation[], now?: number): Board;
