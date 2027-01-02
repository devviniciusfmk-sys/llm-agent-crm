export function appBase(pathname?: string): string;
export function routePath(pathname?: string): string;
export function appUrl(href: string): string | null;
export function navigate(href: string): boolean;
export function crmHref(path: string): string;
export function normalizeLocation(): void;
