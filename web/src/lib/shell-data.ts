import { api as account } from "../d3/client";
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

const fake = import.meta.env.VITE_FAKE_API === "1";
const conversations = (fake ? createFakeApi() : createHttpApi()) as ConversationReads;

export const shellApi: ShellApi = {
  session: () => account.session(),
  listProposals: (status) => account.listProposals(status),
  listConversations: () => conversations.listConversations(),
  subscribe: (refresh) => conversations.subscribe?.(refresh) ?? account.subscribe(refresh),
};
