// Mirrors contracts/openapi.yaml v1.1 (only what the base components need).
export type Role = "manager" | "seller";
export interface User { id: number; name: string; role: Role }
export interface Contact { id: number; name: string; phone: string | null; opted_out: boolean }
export interface Deal {
  id: number; title: string; value_cents: number; currency: string; stage_id: number;
  version: number; stage_entered_at: string; contact: Contact; owner_id: number | null;
  conversation_id: number | null; pending_proposals: number; next_task_due_at: string | null;
}
export interface StageColumn {
  id: number; key: string; name: string; kind: "open" | "won" | "lost";
  total_cents: number; deals: Deal[];
}
export interface Source { chunk_id: number; document_title: string; quote: string }
export interface Message {
  id: number; direction: "in" | "out"; author: "customer" | "agent" | "user";
  body: string; status: string; sources: Source[]; created_at: string; activity_summary?: string;
}
export interface Conversation {
  id: number; contact: Contact; mode: "agent" | "human"; assignee_id: number | null;
  window_open_until: string | null; last_message: Message | null;
}
export interface Proposal {
  id: number; deal: Deal; action: "move_stage" | "set_value" | "set_owner";
  before: Record<string, number>; after: Record<string, number>;
  evidence: { message_id: number; quote: string; body: string };
  status: string; created_at: string;
}
