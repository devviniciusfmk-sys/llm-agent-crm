import type { DemoApi } from "../demo/api";

export interface Api extends Pick<DemoApi, "dealDetail" | "listProposals" | "approve" | "reject" | "undo" | "createTask" | "finishTask"> { [operation: string]: (...args: any[]) => any }
export function createApi(options?: { base?: string }): Api;
