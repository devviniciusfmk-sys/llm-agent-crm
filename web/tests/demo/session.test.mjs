import test from "node:test";
import assert from "node:assert/strict";
import { createDemoApi, DEMO_NOW, getDemoApi } from "../../src/demo/api.js";
import { createFakeApi as boardApi } from "../../src/board/fake.js";
import { createFakeApi as chatApi } from "../../src/conversations/fakeApi.js";
import { createFakeApi as detailApi } from "../../src/workspace/fake.js";
import { filterBoard } from "../../src/demo/filter.js";
import { readHome } from "../../src/workspace/panel.js";

const allDeals = (board) => board.stages.flatMap((s) => s.deals);
const stageOf = (board, id) => board.stages.find((s) => s.deals.some((d) => d.id === id));

test("each screen reads the same page session and a fresh session starts at the original stage", async () => {
  const board = boardApi({ shared: true });
  const chats = chatApi({ shared: true });
  const detail = detailApi({ shared: true });
  assert.equal(board, getDemoApi());
  assert.equal(chats, board);
  assert.equal(detail, board);

  const initial = await board.board();
  const [card] = initial.stages[0].deals;
  const target = initial.stages[1];
  const moved = await board.moveDeal(card.id, { stage_id: target.id, version: card.version, below_id: target.deals[0].id });
  assert.equal((await detail.dealDetail(card.id)).deal.stage_id, target.id);
  assert.equal(stageOf(await board.board(), card.id).deals[0].id, card.id);
  await assert.rejects(board.moveDeal(card.id, { stage_id: target.id, version: card.version }),
    { status: 409, code: "stale_version", current: moved });
  assert.equal(stageOf(await createDemoApi().board(), card.id).id, initial.stages[0].id);
});

test("board totals, linked conversations, tasks and evidence match the sample", async () => {
  const api = createDemoApi();
  const board = await api.board();
  const deals = allDeals(board);
  const conversations = await api.listConversations();
  const pending = await api.listProposals();
  assert.deepEqual(board.stages.map((s) => s.deals.length), [9, 7, 5, 3, 4, 2]);
  assert.equal(new Set(deals.map((d) => d.contact.name)).size, 30);
  assert.equal(conversations.length, 12);
  assert.equal(pending.length, 3);
  for (const stage of board.stages) {
    assert.equal(stage.total_cents, stage.deals.reduce((sum, d) => sum + d.value_cents, 0));
  }
  assert.equal(board.stages.filter((s) => s.kind === "open").reduce((sum, s) => sum + s.total_cents, 0), 69540000);
  assert.equal(board.stages.find((s) => s.kind === "won").total_cents, 11310000);
  assert.ok(deals.every((d) => d.currency === "USD"));
  assert.equal(conversations.filter((c) => c.last_message.direction === "in").length, 5);

  const tasks = (await Promise.all(deals.map((d) => api.dealDetail(d.id)))).flatMap((detail) => detail.tasks);
  assert.equal(tasks.length, 14);
  assert.equal(tasks.filter((t) => Date.parse(t.due_at) < DEMO_NOW && !t.done_at).length, 2);
  for (const c of conversations) {
    assert.match(c.contact.phone, /^\+1[2-9]\d{2}55501\d{2}$/);
    assert.deepEqual(deals.find((d) => d.conversation_id === c.id).contact, c.contact);
  }
  for (const proposal of pending) {
    const messages = await api.listMessages(proposal.deal.conversation_id);
    const source = messages.find((m) => m.id === proposal.evidence.message_id);
    assert.equal(source.body, proposal.evidence.body);
    assert.ok(source.body.includes(proposal.evidence.quote));
    assert.equal(proposal.before.stage_id, proposal.deal.stage_id);
  }
  assert.equal((await api.metrics()).median_first_reply_seconds, 120);
});

test("approval moves the card once, undo keeps its history, and rejection updates the queue", async () => {
  const api = createDemoApi();
  const [proposal, other] = await api.listProposals();
  const moved = await api.approve(proposal.id);
  assert.equal(moved.stage_id, proposal.after.stage_id);
  assert.equal(moved.pending_proposals, 0);
  assert.deepEqual(await api.approve(proposal.id), moved);
  const history = (await api.dealDetail(moved.id)).events;
  const event = history.at(-1);
  assert.equal(event.proposal_id, proposal.id);
  assert.ok(event.can_undo);
  const restored = await api.undo(event.id);
  assert.equal(restored.stage_id, proposal.before.stage_id);
  assert.equal((await api.dealDetail(moved.id)).events.at(-1).undoes_event_id, event.id);
  await assert.rejects(api.undo(event.id), { code: "not_last_event" });
  await api.reject(other.id);
  assert.equal(stageOf(await api.board(), other.deal.id).id, other.before.stage_id);
  assert.equal((await api.listProposals("rejected"))[0].id, other.id);
  assert.equal((await api.metrics()).proposals_accepted_rate, 0.5);
  assert.equal((await api.listProposals()).length, 1);
});

test("sample activity uses summaries and keeps the value update reversible", async () => {
  const api = createDemoApi();
  const { activity: home } = await readHome(api);
  assert.deepEqual(home.map(({ name, text, at }) => [name, text, at.slice(11, 16)]), [
    ["Maya Brooks", "Suggested a move to Proposal", "16:41"],
    ["Maya Brooks", "Replied about financing approval", "16:38"],
    ["Maya Brooks", "Explained the down payment", "16:30"],
    ["Adrian Hayes", "Suggested a move to Negotiation", "16:29"],
    ["Grace Kim", "Asked for a recent energy bill", "16:24"],
  ]);

  const { deal, events, activity } = await api.dealDetail(10);
  const [value] = events.filter(event => event.show_in_activity !== false);
  const [opening] = await api.listMessages(deal.conversation_id);
  assert.equal(opening.body, "Hi! I checked my last few bills. We spend about $600 a month on electricity.");
  assert.equal(opening.created_at, "2027-01-12T15:54:00.000Z");
  assert.deepEqual(activity.map(({ who, title, created_at }) => [who, title, created_at.slice(11, 16)]).sort((a, b) =>
    b[2].localeCompare(a[2])), [
    ["Agent", "Suggested a move to Proposal", "16:41"],
    ["Agent", "Replied about financing approval", "16:38"],
    ["Agent", "Explained the down payment", "16:30"],
    ["Sales team", "Sent an estimate to Maya", "15:56"],
  ]);
  assert.equal(events.filter(event => event.show_in_activity !== false).length, 1);
  assert.equal(value.user_name, "Avery Reed");
  assert.equal(value.action, "set_value");
  assert.equal(value.created_at, "2027-01-12T15:57:00.000Z");
  assert.equal(value.activity_summary, "Set the deal value to $24,800");
  assert.equal(value.can_undo, true);
  assert.equal((await api.undo(value.id)).value_cents, 2400000);
});

test("a stale suggestion expires without overwriting a newer move", async () => {
  const api = createDemoApi();
  const [p] = await api.listProposals();
  await api.moveDeal(p.deal.id, { stage_id: 4, version: p.deal.version });
  await assert.rejects(api.approve(p.id), { status: 409, code: "expired" });
  assert.equal((await api.listProposals("expired"))[0].id, p.id);
  assert.equal((await api.dealDetail(p.deal.id)).deal.stage_id, 4);
});

test("search and owner filters project the board, and finishing a task clears attention", async () => {
  const api = createDemoApi();
  const board = await api.board();
  const chats = await api.listConversations();
  const results = allDeals(filterBoard(board, { query: "  mAyA  ", ownerId: 2 }));
  assert.deepEqual(results.map((d) => d.contact.name), ["Maya Brooks"]);
  assert.deepEqual(allDeals(filterBoard(board, { query: "Maya", ownerId: 3 })), []);
  const ids = (snapshot) => allDeals(filterBoard(snapshot, { attention: true }, chats)).map((d) => d.id);
  assert.deepEqual(ids(board).sort((a, b) => a - b), [3, 10, 11, 17, 22]);
  const { tasks } = await api.dealDetail(11);
  const done = await api.finishTask(tasks[0].id);
  assert.ok(done.done_at);
  assert.deepEqual(await api.finishTask(done.id), done);
  assert.equal((await api.dealDetail(11)).deal.next_task_due_at, null);
  assert.ok(!ids(await api.board()).includes(11));
  assert.equal(allDeals(board).length, 30);
});

test("taking over and replying updates the inbox, thread and outbound metric", async () => {
  const api = createDemoApi();
  const [chat] = await api.listConversations();
  const metrics = await api.metrics();
  const previous = await api.listMessages(chat.id);
  const cited = previous.find((m) => m.sources.length);
  assert.equal(cited.sources[0].document_title, "Residential financing");
  await assert.rejects(api.sendMessage(chat.id, { body: "I'll send the quote." }), { code: "agent_mode" });
  await api.setMode(chat.id, { mode: "human" });
  const reply = await api.sendMessage(chat.id, { body: "I'll send the quote." });
  assert.equal(reply.status, "queued");
  assert.equal((await api.listConversations())[0].last_message.id, reply.id);
  assert.deepEqual(await api.listMessages(chat.id, { before: reply.id }), previous);
  assert.equal((await api.metrics()).outbound_service_messages_month, metrics.outbound_service_messages_month + 1);
});

test("simulated messages stay in the fictional range and a retried delivery adds one reply", async () => {
  const api = createDemoApi();
  await assert.rejects(api.simulateMessage({ phone: "555-0200", body: "Hello" }), { status: 422 });
  const input = { phone: "555-0199", name: "Taylor Finch", body: "What is the down payment?", provider_message_id: "sample-1" };
  const receipt = await api.simulateMessage(input);
  assert.deepEqual(await api.simulateMessage(input), receipt);
  const messages = await api.listMessages(receipt.conversation_id);
  assert.deepEqual(messages.map((m) => m.author), ["customer", "agent"]);
  assert.equal(messages[1].sources[0].document_title, "Residential financing");
  await api.setMode(receipt.conversation_id, { mode: "human" });
  await api.simulateMessage({ phone: "+1 (608) 555-0199", body: "Thank you." });
  assert.equal((await api.listMessages(receipt.conversation_id)).length, 3);
});

test("deal edits and archives update totals while preserving the deal history", async () => {
  const api = createDemoApi();
  const [p] = await api.listProposals();
  const archived = p.deal;
  const original = await api.board();
  const edited = await api.editDeal(archived.id, { version: archived.version, value_cents: archived.value_cents + 50000 });
  const updated = await api.board();
  assert.equal(stageOf(updated, edited.id).total_cents, stageOf(original, edited.id).total_cents + 50000);
  await api.archiveDeal(edited.id, { version: edited.version });
  assert.equal(stageOf(await api.board(), edited.id), undefined);
  assert.equal((await api.listProposals("expired"))[0].id, p.id);
  assert.equal((await api.dealDetail(edited.id)).events.at(-1).action, "archived");
});

test("a seller sees their deals and conversations after switching sessions", async () => {
  const api = createDemoApi();
  const { users } = await api.board();
  const seller = users.find((u) => u.role === "seller");
  const other = allDeals(await api.board()).find((d) => d.owner_id !== seller.id && d.conversation_id);
  await api.logout();
  await assert.rejects(api.session(), { status: 401 });
  await api.login(seller.name.split(" ")[0].toLowerCase() + "@demo.test", "sample");
  const deals = allDeals(await api.board());
  assert.ok(deals.length > 0 && deals.every((d) => d.owner_id === null || d.owner_id === seller.id));
  await assert.rejects(api.dealDetail(other.id), { status: 404 });
  await assert.rejects(api.listMessages(other.conversation_id), { status: 404 });
});
