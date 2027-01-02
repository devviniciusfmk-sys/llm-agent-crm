import type { DemoApi } from "../demo/api";
export { ApiError, getDemoApi } from "../demo/api";
export function createFakeApi(options: { shared: true }): DemoApi;
export function createFakeApi(options?: { now?: () => number; simulator?: boolean }):
  Pick<DemoApi, "listConversations" | "listMessages" | "sendMessage" | "setMode" | "simulateMessage">;
