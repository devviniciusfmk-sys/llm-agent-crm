import test from "node:test";
import assert from "node:assert/strict";
import { getLanguage, initLanguage, setLanguage, stageName, text } from "../../src/lib/i18n.js";
import { quoteForEvent } from "../../src/d3/logic.js";
import { checkRecording, STEP_IDS } from "../../crm/check.js";

test("language defaults to Portuguese and can switch without a reload", () => {
  setLanguage("pt");
  assert.equal(getLanguage(), "pt");
  assert.equal(text("Quadro", "Board"), "Quadro");
  assert.equal(stageName("qualifying", "Qualificando"), "Qualificando");
  setLanguage("en");
  assert.equal(getLanguage(), "en");
  assert.equal(text("Quadro", "Board"), "Board");
  assert.equal(stageName("qualifying", "Qualificando"), "Qualifying");
  assert.equal(stageName("other", "Etapa"), "Etapa");
  setLanguage("pt");
});

function useNavigator(languages) {
  Object.defineProperty(globalThis, "navigator", {
    configurable: true,
    value: { language: languages[0] || "", languages },
  });
}

test("an English browser opens in English until the person chooses", () => {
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
    assert.equal(text("Quadro", "Board"), "Board");
    assert.equal(memory.has("crm-language-chosen"), false);
    useNavigator(["pt-BR"]);
    initLanguage();
    assert.equal(getLanguage(), "pt");
    useNavigator(["pt-PT"]);
    initLanguage();
    assert.equal(getLanguage(), "pt");
    useNavigator(["pt"]);
    initLanguage();
    assert.equal(getLanguage(), "pt");
    useNavigator(["es-ES"]);
    initLanguage();
    assert.equal(getLanguage(), "en");
    useNavigator(["en-US"]);
    setLanguage("pt");
    assert.equal(memory.get("crm-language"), "pt");
    assert.equal(memory.get("crm-language-chosen"), "1");
    initLanguage();
    assert.equal(getLanguage(), "pt");
  } finally {
    globalThis.localStorage = previousStorage;
    Object.defineProperty(globalThis, "navigator", { configurable: true, value: previousNav });
    setLanguage("pt");
  }
});

test("history quote is the literal evidence of the visible deal", () => {
  const event = { proposal_id: 7 };
  const proposals = [
    { id: 7, deal: { id: 3 }, evidence: { quote: "Pode mandar a proposta" } },
    { id: 8, deal: { id: 3 }, evidence: { quote: "outra" } },
    { id: 7, deal: { id: 9 }, evidence: { quote: "não esta" } },
  ];
  assert.equal(quoteForEvent(event, proposals, 3), "Pode mandar a proposta");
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

test("replay accepts eight recorded steps and refuses a fixture", () => {
  assert.equal(checkRecording(recording()).ok, true);
  assert.equal(checkRecording(recording({ test_fixture: true })).reason, "fixture");
  assert.equal(checkRecording(recording({ recorded_replies: false })).reason, "recorded");
  assert.equal(checkRecording(recording({ restart: "observed" })).reason, "replay");
  const short = recording();
  short.steps = short.steps.slice(0, 7);
  assert.equal(checkRecording(short).reason, "steps");
});
