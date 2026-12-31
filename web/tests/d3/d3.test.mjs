import test from "node:test";
import assert from "node:assert/strict";
import { createApi } from "../../src/d3/api.js";
import { createFakeApi } from "../../src/d3/fake.js";
import { approvalEvent, dealIdFrom, describeEvent, duration, errorText, lookup, percent, toIso } from "../../src/d3/logic.js";
import { setLanguage } from "../../src/lib/i18n.js";

const reply = (status, body) => ({ ok: status < 300, status, json: async () => body });

test("writes carry the CSRF token and login does not ask for one", async () => {
  const seen = [];
  const api = createApi({
    fetchImpl: async (url, init) => {
      seen.push([init.method, url, init.headers["X-CSRF-Token"]]);
      return url === "/api/proposals/1/reject" ? reply(204) : reply(200, { csrf_token: "abc", user: {} });
    },
  });
  await api.reject(1);
  await api.login("a@b.demo", "x");
  assert.deepEqual(seen, [
    ["GET", "/api/session", undefined],
    ["POST", "/api/proposals/1/reject", "abc"],
    ["POST", "/api/login", undefined],
  ]);
});

test("an error keeps status and code", async () => {
  const api = createApi({ fetchImpl: async () => reply(409, { code: "expired", message: "m" }) });
  await assert.rejects(api.board(), { status: 409, code: "expired" });
});

test("approve, then undo: a new event, and the value goes back", async () => {
  const api = createFakeApi();
  await api.approve(2);
  await api.approve(2);
  let { deal, events } = await api.dealDetail(2);
  assert.equal(deal.value_cents, 6100000);
  assert.equal(events.length, 2);
  const { event, undone } = approvalEvent(events, 2);
  assert.equal(undone, false);
  await api.undo(event.id);
  ({ deal, events } = await api.dealDetail(2));
  assert.equal(deal.value_cents, 5200000);
  assert.equal(approvalEvent(events, 2).undone, true);
  await assert.rejects(api.undo(event.id), { code: "not_last_event" });
});

test("a proposal expires when the deal changed", async () => {
  const api = createFakeApi();
  api.state.deals[0].stage_id = 4;
  await assert.rejects(api.approve(1), { status: 409, code: "expired" });
  assert.equal((await api.listProposals("expired")).length, 1);
});

test("history and errors are written in Portuguese", async () => {
  setLanguage("pt");
  const api = createFakeApi();
  const names = lookup(await api.board());
  const { events } = await api.dealDetail(1);
  assert.deepEqual(describeEvent(events[1], names), {
    title: "Etapa alterada", who: "Beto Rocha", detail: "Etapa: Novo → Etapa: Qualificando", approved: false,
  });
  assert.equal(errorText({ code: "bad_credentials", status: 401 }), "E-mail ou senha incorretos.");
  assert.equal(errorText({ status: 500 }), "Não deu certo. Tente de novo.");
});

test("numbers and inputs", () => {
  assert.equal(percent(null), "sem dados");
  assert.equal(duration(42), "42 s");
  assert.equal(duration(3900), "1 h 5 min");
  assert.equal(dealIdFrom("?id=7"), 7);
  assert.equal(dealIdFrom("?id=7x"), null);
  assert.equal(toIso(""), null);
});
