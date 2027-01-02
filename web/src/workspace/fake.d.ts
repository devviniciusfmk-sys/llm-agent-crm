import type { Api } from "./api";
import type { DemoApi } from "../demo/api";
export { getDemoApi } from "../demo/api";
export function createFakeApi(options: { shared: true }): DemoApi;
export function createFakeApi(options?: { delay?: number; signedIn?: boolean }): Api;
