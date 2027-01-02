import test from "node:test";
import assert from "node:assert/strict";
import { getLanguage, initLanguage, setLanguage, stageName } from "../../src/lib/i18n.js";
import { quoteForEvent } from "../../src/workspace/logic.js";
import { checkRecording, STEP_IDS } from "../fixtures/check.js";

test("the app stays in English after an old client requests Portuguese", () => {
  setLanguage("pt");
  assert.equal(getLanguage(), "en");
  assert.equal(stageName("new", "Unassigned"), "New");
  assert.equal(stageName("qualifying", "Assessment"), "Qualifying");
  setLanguage("en");
  assert.equal(getLanguage(), "en");
  assert.equal(stageName("new", "Unassigned"), "New");
  assert.equal(stageName("qualifying", "Assessment"), "Qualifying");
  assert.equal(stageName("other", "Stage"), "Stage");
  setLanguage("pt");
});

function useNavigator(languages) {
  Object.defineProperty(globalThis, "navigator", {
    configurable: true,
    value: { language: languages[0] || "", languages },
  });
}

test("the app opens in English regardless of browser or saved language", () => {
  const memory = new Map();
  const previousStorage = globalThis.localStorage;
  const previousNav = globalThis.navigator;
  globalThis.localStorage = {
    getItem: (key) => (memory.has(key) ? memory.get(key) : null),
    setItem: (key, value) => memory.set(key, String(value)),
  };
  try {
    useNavigator(["en-US"]);
    initLanguage();
    assert.equal(getLanguage(), "en");
    assert.equal(stageName("new", "Unassigned"), "New");
    assert.equal(memory.has("crm-language-chosen"), false);
    useNavigator(["pt-BR"]);
    initLanguage();
    assert.equal(getLanguage(), "en");
    useNavigator(["pt-PT"]);
    initLanguage();
    assert.equal(getLanguage(), "en");
    useNavigator(["pt"]);
    initLanguage();
    assert.equal(getLanguage(), "en");
    useNavigator(["es-ES"]);
    initLanguage();
    assert.equal(getLanguage(), "en");
    useNavigator(["en-US"]);
    setLanguage("pt");
    assert.equal(memory.has("crm-language"), false);
    assert.equal(memory.has("crm-language-chosen"), false);
    memory.set("crm-language", "pt");
    memory.set("crm-language-chosen", "1");
    initLanguage();
    assert.equal(getLanguage(), "en");
  } finally {
    globalThis.localStorage = previousStorage;
    Object.defineProperty(globalThis, "navigator", { configurable: true, value: previousNav });
    setLanguage("pt");
  }
});

test("history quote is the literal evidence of the visible deal", () => {
  const event = { proposal_id: 7 };
  const proposals = [
    { id: 7, deal: { id: 3 }, evidence: { quote: "Please send a quote" } },
    { id: 8, deal: { id: 3 }, evidence: { quote: "another" } },
    { id: 7, deal: { id: 9 }, evidence: { quote: "not this one" } },
  ];
  assert.equal(quoteForEvent(event, proposals, 3), "Please send a quote");
  assert.equal(quoteForEvent(event, proposals, 4), "");
  assert.equal(quoteForEvent({ proposal_id: null }, proposals, 3), "");
  assert.equal(quoteForEvent(event, null, 3), "");
});

function recording(extra = {}) {
  return {
    format: "crm-demo-recording",
    version: 1,
    provenance: { recorded_replies: true, restart: "replay", ...extra },
    steps: STEP_IDS.map((id) => ({ id })),
  };
}

test("replay accepts a complete recording and refuses a fixture", () => {
  assert.equal(checkRecording(recording()).ok, true);
  assert.equal(checkRecording(recording({ test_fixture: true })).reason, "fixture");
  assert.equal(checkRecording(recording({ recorded_replies: false })).reason, "recorded");
  assert.equal(checkRecording(recording({ restart: "observed" })).reason, "replay");
  const short = recording();
  short.steps = short.steps.slice(0, 7);
  assert.equal(checkRecording(short).reason, "steps");
});
