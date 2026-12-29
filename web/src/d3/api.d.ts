export interface Api { [operation: string]: (...args: any[]) => any }
export function createApi(options?: { base?: string }): Api;
