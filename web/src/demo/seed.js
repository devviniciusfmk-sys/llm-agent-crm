import { cards, chats, copy, marinaMessages, stages, suggestions, tasks, users } from "./catalog.js";

export const DEMO_NOW = Date.parse("2027-01-12T10:42:00-03:00");
export const DAY = 86400000;
export const iso = (time) => new Date(time).toISOString();

const openings = {
  1: copy("We are planning panels for our shop.", "Estamos pensando em instalar painéis na loja."),
  2: copy("What do you need to size a system for my home?", "Do que precisam para dimensionar o sistema da minha casa?"),
  3: copy("I want to cut the power bill at our farm.", "Quero reduzir a conta de luz da fazenda."),
  4: copy("Can we expand the system on our roof?", "Podemos ampliar o sistema do nosso telhado?"),
  11: copy("I can show Bruno the warehouse roof this week.", "Posso mostrar o telhado do depósito ao Bruno esta semana."),
  12: copy("Will my inverter work with more panels?", "Meu inversor funciona com mais painéis?"),
  13: copy("Here is the bill you asked for.", "Aqui está a conta de luz que você pediu."),
  17: copy("I received the R$ 53,200 quote for the farm.", "Recebi a proposta de R$ 53.200 para a fazenda."),
  18: copy("Could you revise the layout for the house?", "Podem revisar a disposição dos painéis da casa?"),
  19: copy("Does our R$ 38,900 quote cover installation?", "Nossa proposta de R$ 38.900 inclui a instalação?"),
  22: copy("We agreed on R$ 57,500 for the commercial installation.", "Combinamos R$ 57.500 pela instalação comercial."),
};
const firstReplies = {
  1: copy("What type of roof does the shop have?", "Qual é o tipo de telhado da loja?"),
  3: copy("We can arrange a site visit to take measurements.", "Podemos marcar uma visita para tirar as medidas."),
  17: copy("Which part of the proposal would you like to discuss?", "Qual parte da proposta gostaria de discutir?"),
  22: copy("I will update the contract with the agreed price.", "Vou atualizar o contrato com o valor combinado."),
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
    const phone = conversation_id ? "+555390000" + String(conversation_id).padStart(4, "0") : null;
    const entered = now - days * DAY - 3 * 3600000;
    const contact = { id, name, phone, opted_out: false };
    const deal = { id, title, value_cents: price * 100, currency: "BRL", stage_id, owner_id, contact,
      stage_entered_at: iso(entered), version: 1, conversation_id, position: id, archived: false };
    const route = stages.filter((s) => s.kind === "open" && s.id < stage_id).map((s) => s.id);
    route.push(stage_id);
    route.forEach((stage, step) => {
      events.push({ id: events.length + 1, deal_id: id, actor: "user", user_name: users[owner_id - 1].name,
        action: step ? "move_stage" : "created", before: step ? { stage_id: route[step - 1] } : null,
        after: step ? { stage_id: stage } : { title, value_cents: id === 10 ? 2400000 : deal.value_cents, owner_id, stage_id: stage },
        proposal_id: null, undoes_event_id: null, created_at: iso(entered - (route.length - 1 - step) * DAY) });
    });
    deal.version = route.length;
    return deal;
  });

  for (const [dealId, lastAuthor, time, seconds, lastBody] of chats) {
    const deal = deals[dealId - 1];
    const messages = [];
    const append = (author, body, when, source) =>
      messages.push(makeMessage(nextMessage++, author, body, when, source ? [source] : []));
    if (dealId === 10) {
      for (const [author, stamp, body, source] of marinaMessages) append(author, body, at(stamp), source);
    } else {
      const last = at(time);
      const reply = lastAuthor === "customer" ? last - 600000 : last;
      append("customer", openings[dealId], reply - seconds * 1000);
      if (lastAuthor === "customer") append("user", firstReplies[dealId], reply);
      append(lastAuthor, lastBody, last);
    }
    const lastInbound = messages.filter((m) => m.direction === "in").at(-1);
    const human = lastAuthor === "user" || dealId === 22 || dealId === 17;
    conversations.push({ id: deal.conversation_id, contact: deal.contact, mode: human ? "human" : "agent",
      assignee_id: human ? deal.owner_id : null, window_open_until: iso(Date.parse(lastInbound.created_at) + DAY), messages });
  }

  events.push({ id: events.length + 1, deal_id: 10, actor: "user", user_name: "Ana Lima", action: "set_value",
    before: { value_cents: 2400000 }, after: { value_cents: 2480000 }, proposal_id: null, undoes_event_id: null,
    created_at: iso(at("2027-01-12T09:57:00-03:00")) });
  deals[9].version++;
  const proposals = suggestions.map(([deal_id, target, quote], index) => {
    const deal = deals[deal_id - 1];
    const message = conversations[deal.conversation_id - 1].messages.at(-1);
    return { id: index + 1, deal_id, status: "pending", action: "move_stage",
      before: { stage_id: deal.stage_id }, after: { stage_id: target }, created_at: message.created_at,
      evidence: { message_id: message.id, quote, body: message.body } };
  });
  return { users, stages, deals, conversations, proposals, events,
    tasks: tasks.map(([deal_id, time, title], index) => ({ id: index + 1, deal_id, title,
      due_at: iso(at(time)), done_at: null, created_by: "user" })) };
}
