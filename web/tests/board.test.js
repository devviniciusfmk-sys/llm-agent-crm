import { applyMove, columnFromX, dealsIn, explain, filterStages, idle, isNoop, keyboard, matchDeal, neighbours, shownDeals, slotFromY, stageAge, stagesForFilter } from "../src/board/logic.js";
import { setLanguage } from "../src/lib/i18n.js";
import { createApi } from "../src/board/api.js";
import { createFakeApi, makeBoard } from "../src/board/fake.js";
import { createBoardStore } from "../src/board/store.js";

const tests = [];
const test = (name, fn) => tests.push([name, fn]);
const eq = (a, b, m = "") => { if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(`${m} expected ${JSON.stringify(b)} got ${JSON.stringify(a)}`); };
const tick = (ms = 30) => new Promise((r) => setTimeout(r, ms));
const ids = (stages, i) => stages[i].deals.map((d) => d.id);
const fresh = () => makeBoard().stages; // stage1: 1,2,3  stage2: 4,5,6  stage3: 7,8  stage4: 9,10  5: 11  6: 12
const ready = async (options) => {
  const api = createFakeApi(options);
  const store = createBoardStore(api);
  await store.refresh();
  return { api, store };
};

test("neighbours: top, middle, bottom, empty column", () => {
  const s = fresh();
  eq(neighbours(s, 1, 2, 0), { above_id: null, below_id: 4 });
  eq(neighbours(s, 1, 2, 1), { above_id: 4, below_id: 5 });
  eq(neighbours(s, 1, 2, 99), { above_id: 6, below_id: null });
  eq(neighbours(applyMove(s, 11, 1, 0), 1, 5, 0), { above_id: null, below_id: null });
});
test("neighbours ignores the moving card", () => {
  eq(neighbours(fresh(), 1, 1, 1), { above_id: 2, below_id: 3 });
  eq(neighbours(fresh(), 3, 1, 0), { above_id: null, below_id: 1 });
});
test("applyMove is pure and fixes totals", () => {
  const s = fresh(); const t = applyMove(s, 1, 2, 1);
  eq(ids(s, 0), [1, 2, 3]); eq(ids(t, 0), [2, 3]); eq(ids(t, 1), [4, 1, 5, 6]);
  eq(t[0].total_cents + t[1].total_cents, s[0].total_cents + s[1].total_cents);
});
test("isNoop", () => { const s = fresh(); eq(isNoop(s, 2, 1, 1), true); eq(isNoop(s, 2, 1, 0), false); });
test("keyboard: space lifts, arrows move, space drops", () => {
  const s = fresh();
  eq(keyboard(idle, "Enter", s, 1).state.mode, "idle"); // Enter opens the card
  let r = keyboard(idle, " ", s, 1);
  r = keyboard(r.state, "ArrowDown", s, 1);
  r = keyboard(r.state, "ArrowRight", s, 1); eq([r.state.stageId, r.state.index], [2, 1]);
  r = keyboard(r.state, " ", s, 1);
  eq(r.action, { type: "drop", dealId: 1, stageId: 2, index: 1 }); eq(r.state.mode, "idle");
});
test("keyboard: limits, escape, tab", () => {
  const s = fresh();
  let r = keyboard(idle, " ", s, 1);
  r = keyboard(r.state, "ArrowLeft", s, 1); eq(r.state.stageId, 1);
  r = keyboard(r.state, "ArrowUp", s, 1); eq(r.state.index, 0);
  for (let i = 0; i < 6; i++) r = keyboard(r.state, "ArrowDown", s, 1);
  eq(r.state.index, 2);
  eq(keyboard(r.state, "Escape", s, 1).action, { type: "cancel" });
  eq(keyboard(r.state, "Tab", s, 1).action, { type: "cancel" });
});
test("stage names come from the key, in moves and announcements", async () => {
  const api = createFakeApi();
  const store = createBoardStore(api, { stageNames: { new: "Incoming", qualifying: "Assessment" } });
  await store.refresh();
  const s = store.getState().stages;
  eq(s.map((x) => x.name).slice(0, 3), ["Incoming", "Assessment", "Proposal"]); // unknown key keeps the API name
  eq(keyboard(keyboard(idle, " ", s, 1).state, "ArrowRight", s, 1).say, "Assessment, position 1.");
  await store.move(1, 2, 0);
  eq(store.getState().announce.endsWith("moved to Assessment."), true);
});
test("time in stage", () => {
  const now = Date.parse("2026-12-29T12:00:00Z");
  setLanguage("pt");
  eq(stageAge("2026-12-29T11:30:00Z", now), "in stage for less than 1 h");
  eq(stageAge("2026-12-29T13:00:00Z", now), "in stage for less than 1 h");
  eq(stageAge("2026-12-29T07:00:00Z", now), "in stage for 5 h");
  eq(stageAge("2026-12-26T11:00:00Z", now), "in stage for 3 d");
  eq(stageAge("", now), "");
  setLanguage("en");
  eq(stageAge("2026-12-29T11:30:00Z", now), "in stage for less than 1 h");
  eq(stageAge("2026-12-29T07:00:00Z", now), "in stage for 5 h");
  eq(stageAge("2026-12-26T11:00:00Z", now), "in stage for 3 d");
  eq(stageAge("", now), "");
});
test("pointer helpers", () => {
  eq(slotFromY([10, 50, 90], 5), 0); eq(slotFromY([10, 50, 90], 60), 2); eq(slotFromY([], 60), 0);
  const r = [{ left: 0, right: 100 }, { left: 110, right: 210 }];
  eq(columnFromX(r, 50), 0); eq(columnFromX(r, 150), 1); eq(columnFromX(r, 999), 1); eq(columnFromX(r, -9), 0);
});
test("explain errors", () => {
  eq(explain({ status: 409 }).refresh, true); eq(explain({ status: 500 }).refresh, false);
});
test("store: move is optimistic and sends neighbours with version", async () => {
  const { api, store } = await ready({ delay: 10 });
  const done = store.move(1, 2, 1);
  eq(ids(store.getState().stages, 1), [4, 1, 5, 6]); eq([...store.getState().pending], [1]);
  await done;
  eq(api.calls[0], { id: 1, body: { stage_id: 2, version: 1, above_id: 4, below_id: 5 } });
  eq(store.getState().stages[1].deals[1].version, 2); eq(store.getState().pending.size, 0);
});
test("store: server error rolls back", async () => {
  const { api, store } = await ready(); api.failNext = "move";
  await store.move(1, 2, 0);
  eq(ids(store.getState().stages, 0), [1, 2, 3]); eq(store.getState().alert.includes("previous position"), true);
});
test("store: 409 rolls back and refetches", async () => {
  const { api, store } = await ready();
  api.state.stages[0].deals[0].version = 7; // someone else edited card 1
  await store.move(1, 2, 0);
  eq(ids(store.getState().stages, 0), [1, 2, 3]); eq(store.getState().stages[0].deals[0].version, 7);
  eq(api.loads, 2); eq(store.getState().alert.includes("Someone else"), true);
});
test("store: failure of one move keeps the other one in flight", async () => {
  const { api, store } = await ready({ delay: 10 }); api.failNext = "move";
  await Promise.all([store.move(1, 2, 0), store.move(7, 4, 0)]);
  eq(ids(store.getState().stages, 0), [1, 2, 3]); eq(ids(store.getState().stages, 3), [7, 9, 10]);
});
test("store: same card cannot move twice at once", async () => {
  const { api, store } = await ready({ delay: 10 });
  await Promise.all([store.move(1, 2, 0), store.move(1, 3, 0)]);
  eq(api.calls.length, 1);
});
test("store: live change during a move is applied after it", async () => {
  const { api, store } = await ready({ delay: 10 });
  const done = store.move(1, 2, 0);
  await store.refresh(); eq(api.loads, 1); eq(store.getState().stages[1].deals[0].id, 1);
  await done; eq(api.loads, 2);
});
test("store: a load already on the way does not undo a move", async () => {
  const { store } = await ready({ delay: 10 });
  const load = store.refresh(); const move = store.move(1, 2, 0);
  await Promise.all([load, move]);
  eq(store.getState().stages[1].deals[0].id, 1);
});
test("store: error, retry, signed out, empty", async () => {
  const api = createFakeApi(); api.failNext = "board";
  const store = createBoardStore(api);
  await store.refresh(); eq(store.getState().status, "error");
  await store.retry(); eq(store.getState().status, "ready");
  const out = createBoardStore({ board: async () => { throw Object.assign(new Error("x"), { status: 401 }); } });
  await out.refresh(); eq(out.getState().status, "signed-out");
  const empty = await ready({ board: makeBoard([0, 0, 0, 0, 0, 0]) });
  eq(empty.store.getState().status, "ready");
});
test("api: reads the CSRF token once and sends it on writes", async () => {
  const seen = [];
  const api = createApi({ fetchImpl: async (url, o) => {
    seen.push([o.method, url, o.headers["X-CSRF-Token"] ?? null]);
    return { ok: true, json: async () => (url === "/api/session" ? { csrf_token: "t" } : {}) };
  } });
  await api.moveDeal(1, {}); await api.moveDeal(2, {});
  eq(seen, [["GET", "/api/session", null], ["POST", "/api/deals/1/move", "t"], ["POST", "/api/deals/2/move", "t"]]);
});
test("api: 409 carries code and current deal", async () => {
  const api = createApi({ fetchImpl: async () => ({ ok: false, status: 409, json: async () => ({ code: "stale_version", message: "m", current: { id: 1 } }) }) });
  try { await api.board(); throw new Error("no throw"); } catch (e) { eq([e.status, e.code, e.current.id], [409, "stale_version", 1]); }
});
test("api: stream refetches on events and reconnect only", async () => {
  let source, n = 0;
  class FakeSource { constructor() { source = this; this.on = {}; } addEventListener(t, f) { this.on[t] = f; } close() { this.closed = true; } }
  const stop = createApi({ EventSourceImpl: FakeSource }).subscribe(() => n++);
  source.onopen(); eq(n, 0); source.on["deal.changed"](); source.onopen(); eq(n, 2);
  stop(); eq(source.closed, true);
});

test("signed-out button opens the login screen's own route", async () => {
  const read = async (path) => (await fetch(path)).text();
  const route = (await read("../src/screens/login.tsx")).match(/route = \{ path: "([^"]+)"/)[1];
  eq((await read("../src/board/Board.tsx")).match(/href=\{crmHref\("([^"]+)"\)\}>Sign in</)[1], route);
});
test("contact without name shows the phone or Unnamed contact, also after a move", async () => {
  const board = makeBoard();
  const [a, b] = board.stages[0].deals;
  a.contact = { ...a.contact, name: "", phone: "+16085550101" };
  b.contact = { ...b.contact, name: "  ", phone: null };
  const { store } = await ready({ board });
  const names = () => store.getState().stages.flatMap((s) => s.deals).filter((d) => d.id <= 2).map((d) => d.contact.name);
  eq(names(), ["+16085550101", "Unnamed contact"]);
  await store.move(a.id, 2, 0);
  eq(names().sort(), ["+16085550101", "Unnamed contact"]);
});
test("open filter keeps won and lost behind their own counts", () => {
  const stages = fresh();
  eq(stagesForFilter(stages, "open").map((s) => s.kind), ["open", "open", "open", "open"]);
  eq(dealsIn(stagesForFilter(stages, "won")), 1);
  eq(dealsIn(stagesForFilter(stages, "lost")), 1);
  eq(dealsIn(stagesForFilter(stages, "open")), 10);
});
test("extra cards stay hidden until the list is expanded", () => {
  const deals = fresh()[0].deals;
  eq(shownDeals(deals, 2, false), { deals: deals.slice(0, 2), hidden: 1 });
  eq(shownDeals(deals, 2, true).hidden, 0);
  eq(shownDeals(deals, 5, false).hidden, 0);
  eq(shownDeals(deals, 2, false).deals.length, 2);
});
test("applyNames relabels a stage by its key and keeps the deals", async () => {
  const { store } = await ready();
  const idsBefore = store.getState().stages[0].deals.map((d) => d.id);
  store.applyNames({ new: "Incoming" });
  eq(store.getState().stages[0].name, "Incoming");
  eq(store.getState().stages[0].key, "new");
  eq(store.getState().stages[0].deals.map((d) => d.id), idsBefore);
  eq(store.getState().stages[1].name, "Qualifying");
});
test("filters keep owner, search text and deals that need attention", () => {
  const deal = fresh()[0].deals[0];
  const now = Date.parse("2026-12-29T12:00:00Z");
  eq(matchDeal(deal, { ownerId: 99 }), false);
  eq(matchDeal(deal, { query: deal.title.slice(0, 4) }), true);
  eq(matchDeal({ ...deal, title: "Ren\u00e9e roof", contact: { ...deal.contact, name: "Avery" } }, { query: "renee" }), true);
  eq(matchDeal(deal, { query: "no-such-deal" }), false);
  const late = { ...deal, next_task_due_at: "2026-12-01T00:00:00Z", pending_proposals: 0 };
  const calm = { ...deal, next_task_due_at: "2026-12-30T00:00:00Z", pending_proposals: 0 };
  eq(matchDeal(late, { attention: true, now }), true);
  eq(matchDeal(calm, { attention: true, now }), false);
  const soon = new Date(now + 30 * 60000).toISOString();
  eq(matchDeal(calm, { attention: true, now, chat: { window_open_until: soon, last_message: { direction: "in" } } }), true);
  eq(dealsIn(filterStages(fresh(), { query: "no-such-deal" })), 0);
  eq(filterStages(fresh(), { ownerId: deal.owner_id })[0].deals.some((item) => item.id === deal.id), true);
});
test("the board passes one move menu and keeps the sign-in link", async () => {
  const src = await (await fetch("../src/board/Board.tsx")).text();
  const menu = await (await fetch("../src/board/MoveMenu.tsx")).text();
  eq((src.match(/<MoveMenu/g) || []).length, 1);
  eq(src.includes("<select"), false);
  eq(src.includes("onMove={(d"), false);
  eq(src.includes("Move to"), true);
  eq(src.includes("View stage"), true);
  eq(src.includes("Needs attention"), true);
  eq(src.includes("cx-scroll-hint"), true);
  eq(menu.includes("<select"), false);
  eq((menu.match(/<button/g) || []).length, 2);
});
const results = [];
for (const [name, fn] of tests) {
  try { await fn(); results.push({ name, ok: true }); } catch (e) { results.push({ name, ok: false, error: String(e.message || e) }); }
}
const failed = results.filter((r) => !r.ok);
document.getElementById("out").textContent = JSON.stringify({ total: results.length, failed: failed.length, results });
document.title = failed.length ? "FAIL" : "PASS";
