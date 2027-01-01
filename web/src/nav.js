// In-app moves stay on this page, so the demo API instance keeps its edits.
const ROUTES = new Set(["/", "/pipeline", "/painel", "/conversas", "/aprovacoes", "/ficha", "/entrar"]);

export function appBase(pathname = location.pathname) {
  const path = pathname.replace(/\/index\.html$/, "");
  return path === "/crm" || path.startsWith("/crm/") ? "/crm" : "";
}

export function routePath(pathname = location.pathname) {
  let path = pathname.replace(/\/index\.html$/, "").replace(/\/+$/, "") || "/";
  const base = appBase();
  if (base && (path === base || path.startsWith(`${base}/`))) path = path.slice(base.length) || "/";
  return path.startsWith("/") ? path : `/${path}`;
}

export function appUrl(href) {
  const url = new URL(href, location.origin);
  if (url.origin !== location.origin) return null;
  const path = routePath(url.pathname);
  if (!ROUTES.has(path)) return null;
  const base = appBase();
  return `${base}${path}${url.search}${url.hash}`;
}

// Keep native link behavior (copy link, open in a new tab) inside the CRM mount.
export function crmHref(path) {
  return globalThis.location?.origin ? appUrl(path) ?? path : path;
}

export function navigate(href) {
  const next = appUrl(href);
  if (!next) return false;
  if (next !== `${location.pathname}${location.search}${location.hash}`) history.pushState(null, "", next);
  window.dispatchEvent(new PopStateEvent("popstate"));
  return true;
}
