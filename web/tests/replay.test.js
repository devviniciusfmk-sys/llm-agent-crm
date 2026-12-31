import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { test } from "node:test";
import { checkRecording, STEP_IDS } from "../src/replay/check.js";
import { checkRecording as checkPage } from "../crm/check.js";
import { dealSubtitle, formatMoney, keyStep, present } from "../src/replay/view.js";

const stageName = (key, fallback) => `stage:${key}:${fallback ?? ""}`;

function step(id, state) {
  return { id, action: null, response: null, state };
}

function recording(overrides = {}) {
  const deal = {
    id: 1, title: "Gravado pela API", value_cents: 100, currency: "BRL", stage_id: 2, version: 1,
    stage_entered_at: "2026-12-31T12:00:00Z", owner_id: null, conversation_id: null,
    pending_proposals: 0, next_task_due_at: null,
    contact: { id: 1, name: "Pessoa (DEMO)", phone: "+5553900000001", opted_out: false },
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
      { id: 1, direction: "in", author: "customer", body: "Pergunta gravada", status: "read", created_at: "", sources: [] },
      { id: 2, direction: "out", author: "agent", body: "Resposta gravada", status: "sent", created_at: "", sources: [{ chunk_id: 9, document_title: "Documento da API", quote: "Trecho da API" }] },
    ],
  });
  const view = present(file, 1, "pt", stageName);
  assert.equal(view.messages.length, 2);
  assert.equal(view.messages[1].recorded, true);
  assert.equal(view.messages[1].sources[0].title, "Documento da API");
  assert.equal(view.messages[1].sources[0].quote, "Trecho da API");
  assert.equal(view.card.stage, "stage:qualifying:Qualifying");
  assert.equal(view.card.money, formatMoney(100, "BRL", "pt"));
  assert.equal(view.card.title, "Gravado pela API");
  assert.equal(view.recorded, "Resposta gravada, sem IA");
  assert.equal(view.fiction, "Dados fictícios");
});

test("a placeholder stage is not printed beside the deal title", () => {
  assert.equal(dealSubtitle("Sistema residencial (DEMO)", "n"), "Sistema residencial (DEMO)");
  assert.equal(dealSubtitle("Sistema residencial (DEMO)", "stage:k:n"), "Sistema residencial (DEMO)");
  assert.equal(dealSubtitle("Sistema residencial (DEMO)", "Qualificando"), "Sistema residencial (DEMO) · Qualificando");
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

test("the player does not fetch, ask for a password, or accept typed text", () => {
  const source = readFileSync(new URL("../src/replay/index.js", import.meta.url), "utf8");
  const css = readFileSync(new URL("../src/replay/replay.css", import.meta.url), "utf8");
  assert.match(source, /export function mountReplay/);
  assert.match(source, /crm:languagechange/);
  assert.match(source, /from "\.\.\/lib\/i18n\.js"/);
  assert.equal(source.includes("fetch("), false);
  assert.equal(source.includes("password"), false);
  assert.equal(source.includes("textarea"), false);
  assert.equal(source.includes("createElement(\"input\")"), false);
  assert.match(css, /min-width:44px/);
  assert.match(css, /min-height:44px/);
  assert.match(css, /#1464BD/);
});

test("the changed card leads its column and the count stays whole", () => {
  const file = recording();
  const current = file.steps[0].state.deal.deal;
  const other = {
    ...current,
    id: 2,
    title: "Outro",
    contact: { ...current.contact, id: 2, name: "Outro (DEMO)" },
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
  assert.equal(column.deals[0].name, "Pessoa (DEMO)");
  assert.equal(column.deals[1].changed, false);
  assert.equal(column.count, 2);
});

test("stage_changed still leads when approval already has the new stage", () => {
  const file = recording();
  const current = file.steps[0].state.deal.deal;
  const other = {
    ...current,
    id: 2,
    title: "Outro",
    contact: { ...current.contact, id: 2, name: "Outro (DEMO)" },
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
  assert.equal(column.deals[0].name, "Pessoa (DEMO)");
  assert.equal(column.deals[1].name, "Outro (DEMO)");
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
      { id: 1, direction: "in", author: "customer", body: "Pergunta gravada", status: "read", created_at: "", sources: [] },
      { id: 2, direction: "out", author: "agent", body: "Resposta gravada", status: "sent", created_at: "", sources: [{ chunk_id: 9, document_title: "Documento da API", quote: "Trecho da API" }] },
    ],
  });
  const ready = present(file, 1, "pt", stageName);
  assert.equal(ready.screen, "conversation");
  assert.equal(ready.messages[1].changed, true);
  assert.equal(ready.messages[0].changed, true);
  assert.equal(ready.simulator.phone, "+5553900000001");
  assert.equal(ready.nav.find((item) => item.current).label, "Conversas");
  const css = readFileSync(new URL("../src/replay/replay.css", import.meta.url), "utf8");
  assert.match(css, /cx-replay-board/);
  assert.match(css, /cx-replay-chat/);
  assert.match(css, /cx-replay-approve/);
  assert.match(css, /max-width:760px/);
});

test("the demo bar does not style column or conversation headers", () => {
  const html = readFileSync(new URL("../crm/index.html", import.meta.url), "utf8");
  const entry = readFileSync(new URL("../crm/entry.js", import.meta.url), "utf8");
  const style = html.slice(html.indexOf("<style>"), html.indexOf("</style>"));
  assert.match(style, /\.crm-top\{/);
  assert.match(style, /\.crm-lang button\{/);
  assert.match(style, /flex-wrap:nowrap/);
  assert.match(style, /height:64px/);
  assert.match(style, /overflow:hidden/);
  const replayCss = readFileSync(new URL("../src/replay/replay.css", import.meta.url), "utf8");
  assert.equal(replayCss.includes("100dvh - "), false);
  assert.equal(/\bheader\s*\{/.test(style), false);
  assert.equal(/nav button/.test(style), false);
  assert.match(html, /class="crm-top"/);
  assert.match(html, /class="crm-lang"/);
  assert.match(html, /Resposta gravada, sem IA/);
  assert.match(entry, /"Recorded reply, no AI"/);
  assert.equal(entry.split('\"../src/').length, 3);
  const file = recording();
  file.provenance.test_fixture = true;
  assert.equal(checkPage(file).reason, "fixture");
  assert.equal(checkPage(file, { allowFixture: true }).ok, true);
  const shown = { ...file, provenance: { ...file.provenance, test_fixture: false } };
  assert.equal(checkRecording(shown).ok, true);
});

test("the example file is refused until its fixture flag is gone, and the screen uses its own fields", () => {
  const path = new URL("../../../../provas/[M-055 CRM] EXEMPLO-TESTE-08970b0.json", import.meta.url);
  if (!existsSync(path)) return;
  const example = JSON.parse(readFileSync(path, "utf8"));
  assert.equal(checkRecording(example).reason, "fixture");
  const playable = { ...example, provenance: { ...example.provenance } };
  delete playable.provenance.test_fixture;
  assert.equal(checkRecording(playable).ok, true);
  const ready = present(playable, 1, "pt", stageName);
  const recorded = example.steps[1];
  const agent = recorded.state.messages.find((message) => message.author === "agent");
  assert.equal(ready.messages.length, recorded.state.messages.length);
  assert.equal(ready.messages.some((message) => message.recorded), true);
  assert.equal(ready.messages.find((message) => message.recorded).sources[0].title, agent.sources[0].document_title);
  assert.equal(ready.card.title, recorded.state.deal.deal.title);
  assert.equal(ready.card.money, formatMoney(recorded.state.deal.deal.value_cents, recorded.state.deal.deal.currency, "pt"));
  const stage = recorded.state.board.stages.find((item) => item.id === recorded.state.deal.deal.stage_id);
  assert.equal(ready.card.stage, `stage:${stage.key}:${stage.name}`);
});
