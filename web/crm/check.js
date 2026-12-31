// Pure check for a static walkthrough file. No network and no DOM.

export const STEP_IDS = [
  "initial",
  "ready_message",
  "sourced_reply",
  "suggestion",
  "approval",
  "stage_changed",
  "undo",
  "restart",
];

/** @returns {{ ok: true } | { ok: false, reason: string }} */
export function checkRecording(data, options = {}) {
  if (!data || typeof data !== "object") return { ok: false, reason: "shape" };
  if (data.format !== "crm-demo-recording" || data.version !== 1) return { ok: false, reason: "format" };
  const origin = data.provenance;
  if (!origin || typeof origin !== "object") return { ok: false, reason: "provenance" };
  if (origin.test_fixture === true && options.allowFixture !== true) return { ok: false, reason: "fixture" };
  if (origin.recorded_replies !== true) return { ok: false, reason: "recorded" };
  if (origin.restart !== "replay") return { ok: false, reason: "replay" };
  if (!Array.isArray(data.steps) || data.steps.length !== STEP_IDS.length) return { ok: false, reason: "steps" };
  for (let i = 0; i < STEP_IDS.length; i += 1) {
    if (data.steps[i]?.id !== STEP_IDS[i]) return { ok: false, reason: "steps" };
  }
  return { ok: true };
}
