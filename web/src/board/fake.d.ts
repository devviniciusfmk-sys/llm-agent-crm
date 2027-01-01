import type { BoardApi } from "./api";
import type { DemoApi } from "../demo/api";
export { getDemoApi } from "../demo/api";
type Board = Awaited<ReturnType<BoardApi["board"]>>;
export function makeBoard(perStage?: number[]): Board;
export function createFakeApi(options: { shared: true }): DemoApi;
export function createFakeApi(options?: { delay?: number; board?: Board }): BoardApi;
