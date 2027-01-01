import type { DemoApi, Task } from "../demo/api";
import type { Deal, StageColumn } from "../lib/types";

export type HomeApi = Pick<DemoApi, "board" | "metrics" | "listConversations" | "listMessages" |
  "listProposals" | "dealDetail" | "createDeal" | "subscribe">;
export interface HomeData {
  open: StageColumn[];
  openDeals: Deal[];
  won: Deal[];
  firstReply: string;
  contacts: { id: number; name: string }[];
  tasks: (Task & { name: string })[];
  windows: { id: number; name: string; until: string }[];
  pending: { id: number; name: string; change: string }[];
  activity: { key: string; at: string; kind: "reply" | "suggestion"; name: string; text: string; href: string }[];
}
export function homeApi(demo: boolean): HomeApi;
export function homeClock(demo: boolean): number;
export function readHome(api: HomeApi): Promise<HomeData>;
export function dealValue(deals: Deal[]): string;
