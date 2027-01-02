import type { BoardApi } from "../board/api";
import type { Conversation, Deal, Message, Proposal, User } from "../lib/types";
export { ApiError } from "../board/api";
export const DEMO_NOW: number;
export interface DemoOptions {
  now?: () => number;
  signedIn?: boolean;
  simulator?: boolean;
  delay?: number;
}
export interface Session { user: User; csrf_token: string; recorded_replies: boolean }
export interface Task {
  id: number; deal_id: number; title: string; due_at: string; done_at: string | null; created_by: "user" | "agent";
}
export interface DealEvent {
  id: number; actor: "user" | "agent" | "system"; user_name: string | null; action: string;
  before: Record<string, unknown> | null; after: Record<string, unknown>;
  proposal_id: number | null; undoes_event_id: number | null; can_undo: boolean; created_at: string;
  show_in_activity?: false; activity_summary?: string;
}
export interface DealActivity {
  key: string; who: string; title: string; created_at: string;
}
export interface Metrics {
  conversion_by_stage: Record<string, number>; idle_days_by_stage: Record<string, number>;
  median_first_reply_seconds: number | null; proposals_accepted_rate: number | null; outbound_service_messages_month: number;
}
export interface DemoApi extends BoardApi {
  session(): Promise<Session>;
  login(email: string, password: string): Promise<Session>;
  logout(): Promise<null>;
  createDeal(body: { contact_id: number; title: string; value_cents?: number }): Promise<Deal>;
  editDeal(id: number, body: { version: number; title?: string; owner_id?: number | null; value_cents?: number }): Promise<Deal>;
  archiveDeal(id: number, body: { version: number }): Promise<null>;
  dealDetail(id: number): Promise<{ deal: Deal; events: DealEvent[]; tasks: Task[]; activity?: DealActivity[] }>;
  listProposals(status?: "pending" | "approved" | "rejected" | "expired"): Promise<Proposal[]>;
  approve(id: number): Promise<Deal>;
  reject(id: number): Promise<null>;
  undo(eventId: number): Promise<Deal>;
  createTask(dealId: number, body: { title: string; due_at: string }): Promise<Task>;
  finishTask(id: number): Promise<Task>;
  listConversations(): Promise<Conversation[]>;
  listMessages(id: number, options?: { before?: number }): Promise<Message[]>;
  setMode(id: number, body: { mode: "human" | "agent" }): Promise<Conversation>;
  sendMessage(id: number, body: { body: string }): Promise<Message>;
  simulateMessage(body: { body: string; phone?: string; wa_user_id?: string; name?: string; provider_message_id?: string }):
    Promise<{ accepted: true; conversation_id: number }>;
  metrics(): Promise<Metrics>;
}
export function createDemoApi(options?: DemoOptions): DemoApi;
export function getDemoApi(): DemoApi;
