import { cards, chats, quoteConversation, stages, suggestions, tasks, users } from "./catalog.js";
import { money } from "../lib/display-format.js";

export const DEMO_NOW = Date.parse("2027-01-12T10:42:00-06:00");
export const DAY = 86400000;
export const iso = (time) => new Date(time).toISOString();
const sampleActivityDealId = 10;

const openings = {
  1: "We are planning panels for our shop.",
  2: "What do you need to size a system for my home?",
  3: "I want to cut the power bill at our farm.",
  4: "Can we expand the system on our roof?",
  11: "I can show Ben the warehouse roof this week.",
  12: "Will my inverter work with more panels?",
  13: "Here is the bill you asked for.",
  17: "I received the $53,200 quote for the farm.",
  18: "Could you revise the layout for the house?",
  19: "Does our $38,900 quote cover installation?",
  22: "We agreed on $57,500 for the commercial installation.",
};
const firstReplies = {
  1: "What type of roof does the shop have?",
  3: "We can arrange a site visit to take measurements.",
  17: "Which part of the proposal would you like to discuss?",
  22: "I will update the contract with the agreed price.",
};

export function makeMessage(id, author, body, time, sources = []) {
  const inbound = author === "customer";
  return { id, author, body, direction: inbound ? "in" : "out",
    status: inbound ? "received" : "delivered", sources, created_at: iso(time) };
}

export function makeSeed(now = DEMO_NOW) {
  // Keep all dates on the same clock, even in an isolated instance with a custom clock.
  const offset = now - DEMO_NOW;
  const at = (time) => Date.parse(time) + offset;
  const conversations = [];
  const events = [];
  let nextMessage = 1;
  const deals = cards.map(([name, title, price, stage_id, owner_id, days], index) => {
    const id = index + 1;
    const chat = chats.findIndex(([dealId]) => dealId === id);
    const conversation_id = chat < 0 ? null : chat + 1;
    const phone = conversation_id ? "+1608555" + String(99 + conversation_id).padStart(4, "0") : null;
    const entered = now - days * DAY - 3 * 3600000;
    const contact = { id, name, phone, opted_out: false };
    const deal = { id, title, value_cents: price * 100, currency: "USD", stage_id, owner_id, contact,
      stage_entered_at: iso(entered), version: 1, conversation_id, position: id, archived: false };
    const route = stages.filter((s) => s.kind === "open" && s.id < stage_id).map((s) => s.id);
    route.push(stage_id);
    route.forEach((stage, step) => {
      events.push({ id: events.length + 1, deal_id: id, actor: "user", user_name: users[owner_id - 1].name,
        action: step ? "move_stage" : "created", before: step ? { stage_id: route[step - 1] } : null,
        after: step ? { stage_id: stage } : { title, value_cents: id === sampleActivityDealId ? 2400000 : deal.value_cents, owner_id, stage_id: stage },
        proposal_id: null, undoes_event_id: null, created_at: iso(entered - (route.length - 1 - step) * DAY),
        ...(id === sampleActivityDealId && { show_in_activity: false }) });
    });
    deal.version = route.length;
    return deal;
  });

  for (const [dealId, lastAuthor, time, seconds, lastBody, lastSummary] of chats) {
    const deal = deals[dealId - 1];
    const messages = [];
    const append = (author, body, when, source, summary) => {
      const message = makeMessage(nextMessage++, author, body, when, source ? [source] : []);
      if (summary) message.activity_summary = summary;
      messages.push(message);
    };
    if (dealId === sampleActivityDealId) {
      for (const [author, stamp, body, source, summary] of quoteConversation) append(author, body, at(stamp), source, summary);
    } else {
      const last = at(time);
      const reply = lastAuthor === "customer" ? last - 600000 : last;
      append("customer", openings[dealId], reply - seconds * 1000);
      if (lastAuthor === "customer") append("user", firstReplies[dealId], reply);
      append(lastAuthor, lastBody, last, null, lastSummary);
    }
    const lastInbound = messages.filter((m) => m.direction === "in").at(-1);
    const human = lastAuthor === "user" || dealId === 22 || dealId === 17;
    conversations.push({ id: deal.conversation_id, contact: deal.contact, mode: human ? "human" : "agent",
      assignee_id: human ? deal.owner_id : null, window_open_until: iso(Date.parse(lastInbound.created_at) + DAY), messages });
  }

  const sampleDeal = deals[sampleActivityDealId - 1];
  events.push({ id: events.length + 1, deal_id: sampleDeal.id, actor: "user", user_name: users[sampleDeal.owner_id - 1].name, action: "set_value",
    before: { value_cents: 2400000 }, after: { value_cents: sampleDeal.value_cents }, proposal_id: null, undoes_event_id: null,
    activity_summary: `Set the deal value to ${money(sampleDeal.value_cents, sampleDeal.currency)}`,
    created_at: iso(at("2027-01-12T09:57:00-06:00")) });
  sampleDeal.version++;
  const proposals = suggestions.map(([deal_id, target, quote], index) => {
    const deal = deals[deal_id - 1];
    const message = conversations[deal.conversation_id - 1].messages.at(-1);
    return { id: index + 1, deal_id, status: "pending", action: "move_stage",
      before: { stage_id: deal.stage_id }, after: { stage_id: target }, created_at: message.created_at,
      evidence: { message_id: message.id, quote, body: message.body } };
  });
  return { users, stages, deals, conversations, proposals, events, sampleActivityDealId,
    tasks: tasks.map(([deal_id, time, title], index) => ({ id: index + 1, deal_id, title,
      due_at: iso(at(time)), done_at: null, created_by: "user" })) };
}
