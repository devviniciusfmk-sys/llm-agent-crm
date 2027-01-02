import { demo } from "./runtime";
import { api } from "../workspace/client";
import { createHttpApi } from "../conversations/httpApi.js";
import { createFakeApi } from "../conversations/fakeApi.js";
import type { Conversation, User } from "./types";

interface ConversationReads {
  listConversations(): Promise<Conversation[]>;
  subscribe?(refresh: () => void): () => void;
}

export interface ShellApi {
  session(): Promise<{ user: User }>;
  listConversations(): Promise<Conversation[]>;
  listProposals(status: "pending"): Promise<unknown[]>;
  subscribe(refresh: () => void): () => void;
}

const conversations = (demo ? createFakeApi({ shared: true }) : createHttpApi()) as ConversationReads;

export const shellApi: ShellApi = {
  session: () => api.session(),
  listProposals: (status) => api.listProposals(status),
  listConversations: () => conversations.listConversations(),
  subscribe: (refresh) => conversations.subscribe?.(refresh) ?? api.subscribe(refresh),
};
