import { getLanguage } from "../lib/i18n.js";
import { createLocalApi } from "./engine.js";
import { DEMO_NOW, makeSeed } from "./seed.js";

export { ApiError } from "../board/api.js";
export { DEMO_NOW } from "./seed.js";

export function createDemoApi({ now = () => DEMO_NOW, language = getLanguage, ...options } = {}) {
  const allowPhone = (digits) => /^555390000[0-9]{4}$/.test(digits) || digits === "5553999990000";
  return createLocalApi(structuredClone(makeSeed(now())), { ...options, now, language, allowPhone });
}

// One module instance per loaded page. Navigate or switch languages without resetting data.
let shared;
export function getDemoApi() { return shared ??= createDemoApi(); }
