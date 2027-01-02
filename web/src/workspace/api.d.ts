import type { DemoApi } from "../demo/api";

export interface Api extends Pick<DemoApi, "session" | "login" | "board" | "dealDetail" | "listProposals" |
  "approve" | "reject" | "undo" | "createTask" | "finishTask" | "metrics" | "subscribe"> {
  logout(): Promise<unknown>;
}
export function createApi(options?: { base?: string }): Api;
