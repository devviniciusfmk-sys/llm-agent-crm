import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { checkRecording as checkPage, STEP_IDS } from "./fixtures/check.js";
import { dealSubtitle, formatMoney, keyStep, present } from "./fixtures/view.js";

const checkRecording = (data) => checkPage(data, { allowFixture: false });
const read = (file) => readFileSync(new URL("../src/" + file, import.meta.url), "utf8");
const stageName = (key, fallback) => `stage:${key}:${fallback ?? ""}`;

function step(id, state) {
  return { id, action: null, response: null, state };
}

function recording(overrides = {}) {
  const deal = {
    id: 1, title: "Saved by the API", value_cents: 100, currency: "USD", stage_id: 2, version: 1,
    stage_entered_at: "2026-12-31T12:00:00Z", owner_id: null, conversation_id: null,
    pending_proposals: 0, next_task_due_at: null,
    contact: { id: 1, name: "Customer (DEMO)", phone: "+16085550100", opted_out: false },
  };
  const board = {
    stages: [{ id: 2, key: "qualifying", name: "Qualifying", kind: "open", total_cents: 100, deals: [deal] }],
    users: [],
  };
  const base = {
    board, conversations: [], conversation: null, messages: [], proposals: [],
    deal: { deal, events: [], tasks: [] },
  };
  return {
    format: "crm-demo-recording",
    version: 1,
    provenance: { recorded_replies: true, restart: "replay", test_fixture: false },
    steps: STEP_IDS.map((id) => step(id, base)),
    ...overrides,
  };
}

test("a fixture, a live reset, and a short file are refused", () => {
  const file = recording();
  assert.equal(checkRecording(file).ok, true);
  assert.deepEqual(checkRecording({ ...file, provenance: { ...file.provenance, test_fixture: true } }), { ok: false, reason: "fixture" });
  assert.equal(checkRecording({ ...file, provenance: { ...file.provenance, recorded_replies: false } }).reason, "recorded");
  assert.equal(checkRecording({ ...file, provenance: { ...file.provenance, restart: "observed" } }).reason, "replay");
  assert.equal(checkRecording({ ...file, steps: file.steps.slice(0, 7) }).reason, "steps");
});

test("the second step can already show the recorded reply and its source", () => {
  const file = recording();
  file.steps[1] = step("ready_message", {
    ...file.steps[1].state,
    messages: [
      { id: 1, direction: "in", author: "customer", body: "Saved question", status: "read", created_at: "", sources: [] },
      { id: 2, direction: "out", author: "agent", body: "Saved answer", status: "sent", created_at: "", sources: [{ chunk_id: 9, document_title: "API document", quote: "API excerpt" }] },
    ],
  });
  const view = present(file, 1, "pt", stageName);
  assert.equal(view.messages.length, 2);
  assert.equal(view.messages[1].recorded, true);
  assert.equal(view.messages[1].sources[0].title, "API document");
  assert.equal(view.messages[1].sources[0].quote, "API excerpt");
  assert.equal(view.card.stage, "stage:qualifying:Qualifying");
  assert.equal(view.card.money, formatMoney(100, "USD", "pt"));
  assert.equal(view.card.title, "Saved by the API");
  assert.equal(view.recorded, "Recorded reply, no AI");
  assert.equal(view.fiction, "Fictional data");
  assert.equal(view.position, present(file, 1, "en", stageName).position);
});

test("a placeholder stage is not printed beside the deal title", () => {
  assert.equal(dealSubtitle("Residential solar (DEMO)", "n"), "Residential solar (DEMO)");
  assert.equal(dealSubtitle("Residential solar (DEMO)", "stage:k:n"), "Residential solar (DEMO)");
  assert.equal(dealSubtitle("Residential solar (DEMO)", "Assessment"), "Residential solar (DEMO) · Assessment");
  assert.equal(dealSubtitle("Recorded by the API", "Qualifying"), "Recorded by the API · Qualifying");
});

test("english chrome follows the language and arrows stay inside the eight steps", () => {
  const view = present(recording(), 0, "en", stageName);
  assert.equal(view.position, "1 of 8");
  assert.equal(view.controls.next.label, "Next");
  assert.equal(view.controls.prev.disabled, true);
  assert.equal(view.fiction, "Fictional data");
  assert.equal(keyStep("ArrowLeft", 0, 8), 0);
  assert.equal(keyStep("ArrowRight", 7, 8), 7);
  assert.equal(keyStep("Home", 4, 8), 0);
  assert.equal(keyStep("End", 0, 8), 7);
});

test("the demo entry stays local and opens without credentials or a text prompt", () => {
  const source = read("demo/api.js");
  const css = read("board/board.css");
  assert.match(source, /export function createDemoApi/);
  assert.match(source, /createLocalApi/);
  assert.match(read("lib/i18n.js"), /documentElement.lang = "en"/);
  assert.equal(source.includes("fetch("), false);
  assert.equal(source.includes("password"), false);
  assert.equal(source.includes("textarea"), false);
  assert.equal(source.includes('createElement("input")'), false);
  assert.match(css, /min-width:44px/);
  assert.match(css, /min-height:44px/);
  assert.match(read("styles/tokens.css"), /--focus: #455fd2/);
});

test("the changed card leads its column and the count stays whole", () => {
  const file = recording();
  const current = file.steps[0].state.deal.deal;
  const other = {
    ...current,
    id: 2,
    title: "Other",
    contact: { ...current.contact, id: 2, name: "Other (DEMO)" },
  };
  const moved = { ...current, stage_id: 3 };
  file.steps[5] = step("stage_changed", {
    ...file.steps[4].state,
    board: {
      stages: [{
        id: 3, key: "proposal", name: "Proposal", kind: "open", total_cents: 200,
        deals: [other, moved],
      }],
      users: [],
    },
    deal: { deal: moved, events: [], tasks: [] },
  });
  const column = present(file, 5, "pt", stageName).stages.find((item) => item.focus);
  assert.equal(column.deals[0].changed, true);
  assert.equal(column.deals[0].name, "Customer (DEMO)");
  assert.equal(column.deals[1].changed, false);
  assert.equal(column.count, 2);
});

test("stage_changed still leads when approval already has the new stage", () => {
  const file = recording();
  const current = file.steps[0].state.deal.deal;
  const other = {
    ...current,
    id: 2,
    title: "Other",
    contact: { ...current.contact, id: 2, name: "Other (DEMO)" },
  };
  const moved = { ...current, stage_id: 3 };
  const board = {
    stages: [{
      id: 3, key: "proposal", name: "Proposal", kind: "open", total_cents: 200,
      deals: [other, moved],
    }],
    users: [],
  };
  const state = {
    ...file.steps[4].state,
    board,
    deal: { deal: moved, events: [], tasks: [] },
  };
  file.steps[4] = step("approval", state);
  file.steps[5] = step("stage_changed", state);
  const approved = present(file, 4, "pt", stageName);
  assert.equal(approved.screen, "approval");
  assert.equal(approved.card.stage, "stage:proposal:Proposal");
  const column = present(file, 5, "pt", stageName).stages.find((item) => item.focus);
  assert.equal(column.deals[0].changed, true);
  assert.equal(column.deals[0].name, "Customer (DEMO)");
  assert.equal(column.deals[1].name, "Other (DEMO)");
  assert.equal(column.deals[1].changed, false);
  assert.equal(column.count, 2);
});

test("each step uses the app screen and the new message is the change", () => {
  const file = recording();
  assert.equal(present(file, 0, "pt", stageName).screen, "board");
  assert.equal(present(file, 4, "pt", stageName).screen, "approval");
  assert.equal(present(file, 5, "en", stageName).screen, "board");
  file.steps[1] = step("ready_message", {
    ...file.steps[1].state,
    messages: [
      { id: 1, direction: "in", author: "customer", body: "Saved question", status: "read", created_at: "", sources: [] },
      { id: 2, direction: "out", author: "agent", body: "Saved answer", status: "sent", created_at: "", sources: [{ chunk_id: 9, document_title: "API document", quote: "API excerpt" }] },
    ],
  });
  const ready = present(file, 1, "pt", stageName);
  assert.equal(ready.screen, "conversation");
  assert.equal(ready.messages[1].changed, true);
  assert.equal(ready.messages[0].changed, true);
  assert.equal(ready.simulator.phone, "+16085550100");
  assert.equal(ready.nav.find((item) => item.current).label, "Conversations");
  const css = read("board/board.css");
  assert.match(css, /cx-pipeline/);
  assert.match(read("conversations/inbox.css"), /inbox-screen/);
  assert.match(read("workspace/agent.css"), /agent-workspace/);
  assert.match(css, /max-width:760px/);
});

test("the static page opens the app and has no language switch", () => {
  const html = readFileSync(new URL("../crm/index.html", import.meta.url), "utf8");
  const entry = readFileSync(new URL("../crm/entry.js", import.meta.url), "utf8");
  const shellCss = read("styles/base.css");
  assert.match(html, /lang="en"/);
  assert.match(html, /src="\/src\/main\.tsx"/);
  assert.equal(html.includes("data-lang"), false);
  assert.equal(html.includes("crm-lang"), false);
  assert.equal(html.includes(">PT<"), false);
  assert.equal(html.includes(">EN<"), false);
  assert.equal(entry.includes("data-lang"), false);
  assert.equal(entry.includes("setLanguage"), false);
  assert.equal(shellCss.includes("100dvh - "), false);
  const file = recording();
  file.provenance.test_fixture = true;
  assert.equal(checkPage(file).reason, "fixture");
  assert.equal(checkPage(file, { allowFixture: true }).ok, true);
  const shown = { ...file, provenance: { ...file.provenance, test_fixture: false } };
  assert.equal(checkRecording(shown).ok, true);
});
