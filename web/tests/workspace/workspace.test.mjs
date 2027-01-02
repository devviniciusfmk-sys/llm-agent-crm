import test from "node:test";
import assert from "node:assert/strict";
import { createApi } from "../../src/workspace/api.js";
import { createFakeApi } from "../../src/workspace/fake.js";
import { approvalEvent, dealIdFrom, describeEvent, describeSide, duration, errorText, lookup, percent, queueChange, splitQuote, toIso } from "../../src/workspace/logic.js";
import { getLanguage, setLanguage } from "../../src/lib/i18n.js";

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

test("history and errors are written in English", async () => {
  setLanguage("pt");
  const api = createFakeApi();
  const names = lookup(await api.board());
  const { events } = await api.dealDetail(1);
  assert.deepEqual(describeEvent(events[1], names), {
    title: "Stage changed", who: "Avery Reed", detail: "Stage: New → Stage: Qualifying", approved: false,
  });
  assert.equal(errorText({ code: "bad_credentials", status: 401 }), "Incorrect email or password.");
  assert.equal(errorText({ status: 500 }), "Unable to continue. Try again.");
});

test("the queue names origin and destination in the language being read", () => {
  const previous = getLanguage();
  const names = lookup({
    stages: [
      { id: 1, key: "new", name: "New" },
      { id: 3, key: "proposal", name: "Proposal" },
    ],
    users: [],
  });
  try {
    setLanguage("pt");
    assert.equal(queueChange({ stage_id: 1 }, { stage_id: 3 }, names, "USD"), "New → Proposal");
    assert.equal(describeSide({ stage_id: 1 }, names, "USD"), "Stage: New");
    assert.equal(describeSide({ stage_id: 3 }, names, "USD"), "Stage: Proposal");
    setLanguage("en");
    assert.equal(queueChange({ stage_id: 1 }, { stage_id: 3 }, names, "USD"), "New → Proposal");
    assert.equal(describeSide({ stage_id: 3 }, names, "USD"), "Stage: Proposal");
    assert.deepEqual(
      splitQuote("I need a quote for my house and a visit on Friday.", "quote for my house"),
      { before: "I need a ", quote: "quote for my house", after: " and a visit on Friday." },
    );
    assert.deepEqual(splitQuote("whole sentence", "whole sentence"), { before: "", quote: "whole sentence", after: "" });
    assert.deepEqual(splitQuote("whole sentence", ""), { before: "whole sentence", quote: "", after: "" });
    assert.deepEqual(splitQuote("whole sentence", "absent"), { before: "whole sentence", quote: "", after: "" });
  } finally {
    setLanguage(previous);
  }
});

test("numbers and inputs", () => {
  assert.equal(percent(null), "no data");
  assert.equal(duration(42), "42 s");
  assert.equal(duration(3900), "1 h 5 min");
  assert.equal(dealIdFrom("?id=7"), 7);
  assert.equal(dealIdFrom("?id=7x"), null);
  assert.equal(toIso(""), null);
});
