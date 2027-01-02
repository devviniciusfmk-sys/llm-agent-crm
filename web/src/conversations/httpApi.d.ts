import type { DemoApi } from "../demo/api";
export type InboxApi = Pick<DemoApi, "board" | "dealDetail" | "listConversations" | "listMessages" |
  "listProposals" | "approve" | "reject" | "createTask" | "finishTask" | "setMode" |
  "sendMessage" | "simulateMessage" | "subscribe">;
export function createHttpApi(options?: { csrfToken?: () => string }): InboxApi;
