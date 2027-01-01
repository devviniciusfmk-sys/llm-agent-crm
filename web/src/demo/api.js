import { createLocalApi } from "./engine.js";
import { DEMO_NOW, makeSeed } from "./seed.js";

export { ApiError } from "../board/api.js";
export { DEMO_NOW } from "./seed.js";

// Accept the local fictional number and the national or international US form.
function normalizePhone(digits) {
  if (/^55501[0-9]{2}$/.test(digits)) return "1608" + digits;
  if (/^[2-9][0-9]{2}55501[0-9]{2}$/.test(digits)) return "1" + digits;
  return /^1[2-9][0-9]{2}55501[0-9]{2}$/.test(digits) ? digits : null;
}

export function createDemoApi({ now = () => DEMO_NOW, ...options } = {}) {
  return createLocalApi(structuredClone(makeSeed(now())), { ...options, now, normalizePhone });
}

// One module instance per loaded page. Navigation preserves edits until the next reload.
let shared;
export function getDemoApi() { return shared ??= createDemoApi(); }
