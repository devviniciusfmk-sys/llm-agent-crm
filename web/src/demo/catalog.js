// Localized sample text is resolved when the API returns a snapshot.
export const copy = (en, pt) => ({ en, pt });

export const stages = [
  { id: 1, key: "new", name: copy("New", "Novo"), kind: "open" },
  { id: 2, key: "qualifying", name: copy("Qualifying", "Qualificação"), kind: "open" },
  { id: 3, key: "proposal", name: copy("Proposal", "Proposta"), kind: "open" },
  { id: 4, key: "negotiation", name: copy("Negotiation", "Negociação"), kind: "open" },
  { id: 5, key: "won", name: copy("Won", "Ganho"), kind: "won" },
  { id: 6, key: "lost", name: copy("Lost", "Perdido"), kind: "lost" },
];

export const users = [
  { id: 1, name: "Marta Nunes", role: "manager" },
  { id: 2, name: "Ana Lima", role: "seller" },
  { id: 3, name: "Bruno Reis", role: "seller" },
];

const commercial = copy("Commercial solar", "Solar comercial");
const residential = copy("Residential solar", "Solar residencial");
const farm = copy("Farm solar", "Solar rural");
const system = copy("System expansion", "Ampliação do sistema");
const annual = copy("Annual maintenance", "Manutenção anual");

// Contact, product, price in reais, stage, owner and days in stage.
export const cards = [
  ["Rafael Dias", commercial, 36500, 1, 3, 0],
  ["Bianca Torres", residential, 19200, 1, 2, 1],
  ["Joel Prado", farm, 41800, 1, 3, 1],
  ["Nina Sampaio", system, 12800, 1, 2, 2],
  ["Hugo Melo", annual, 2400, 1, 2, 2],
  ["Gabriela Furtado", residential, 23600, 1, 3, 2],
  ["Vicente Rocha", residential, 18200, 1, 3, 2],
  ["Lara Vidal", commercial, 39600, 1, 2, 3],
  ["Dênis Pontes", residential, 21300, 1, 3, 3],
  ["Marina Costa", residential, 24800, 2, 2, 2],
  ["Caio Ramos", commercial, 48500, 2, 3, 3],
  ["Lívia Alves", system, 11600, 2, 2, 1],
  ["Pedro Moura", residential, 21600, 2, 3, 3],
  ["Ester Diniz", farm, 34400, 2, 2, 4],
  ["Diego Farias", commercial, 56300, 2, 3, 5],
  ["Bruna Reisner", residential, 26100, 2, 2, 6],
  ["André Matos", farm, 53200, 3, 3, 4],
  ["Sofia Campos", residential, 27800, 3, 2, 2],
  ["Thiago Luz", commercial, 38900, 3, 2, 5],
  ["Rita Lopes", system, 14800, 3, 3, 6],
  ["Bento Paiva", residential, 25500, 3, 2, 7],
  ["Helena Góis", commercial, 57500, 4, 3, 5],
  ["Carlos Neri", residential, 29200, 4, 2, 4],
  ["Iara Teles", system, 9800, 4, 3, 3],
  ["Roberta Sá", residential, 22700, 5, 2, 2],
  ["Yuri Neves", commercial, 46200, 5, 3, 4],
  ["Alice Pires", annual, 3200, 5, 3, 6],
  ["Geraldo Vaz", farm, 41000, 5, 2, 7],
  ["Dora Teixeira", system, 11700, 6, 3, 7],
  ["Murilo Bueno", residential, 22400, 6, 2, 9],
];

export const tasks = [
  [22, "2027-01-11T16:00:00-03:00", copy("Send revised contract", "Enviar contrato revisado")],
  [11, "2027-01-12T09:00:00-03:00", copy("Confirm site visit", "Confirmar visita técnica")],
  [10, "2027-01-12T11:00:00-03:00", copy("Draft solar quote", "Preparar proposta")],
  [1, "2027-01-12T11:30:00-03:00", copy("Call about roof size", "Ligar sobre o tamanho do telhado")],
  [17, "2027-01-12T13:30:00-03:00", copy("Discuss payment terms", "Discutir pagamento")],
  [2, "2027-01-12T14:00:00-03:00", copy("Request energy bill", "Pedir conta de luz")],
  [18, "2027-01-12T15:30:00-03:00", copy("Update quote", "Revisar proposta")],
  [12, "2027-01-13T09:30:00-03:00", copy("Review inverter specs", "Rever dados do inversor")],
  [3, "2027-01-13T10:00:00-03:00", copy("Check site access", "Conferir acesso ao local")],
  [19, "2027-01-13T11:00:00-03:00", copy("Call purchasing", "Ligar para compras")],
  [4, "2027-01-13T14:00:00-03:00", copy("Confirm panel count", "Confirmar nº de painéis")],
  [10, "2027-01-13T14:00:00-03:00", copy("Follow up on financing", "Retomar o financiamento")],
  [13, "2027-01-13T16:00:00-03:00", copy("Review energy bill", "Rever conta de luz")],
  [20, "2027-01-14T14:00:00-03:00", copy("Check availability", "Checar disponibilidade")],
];

// Deal, last author, last message time, first reply in seconds, last message.
export const chats = [
  [10, "customer", "2027-01-12T10:41:00-03:00", 120, copy("That works for me. Can you send me a quote?", "Assim fica bom. Pode me mandar uma proposta?")],
  [1, "customer", "2027-01-12T10:35:00-03:00", 83, copy("Do you install on metal roofs?", "Vocês instalam em telhado de zinco?")],
  [17, "customer", "2027-01-12T10:29:00-03:00", 167, copy("Let’s talk about payment terms.", "Podemos negociar o pagamento?")],
  [2, "agent", "2027-01-12T10:24:00-03:00", 71, copy("Could you share a recent bill?", "Pode enviar uma conta recente?")],
  [11, "user", "2027-01-12T10:12:00-03:00", 143, copy("Is Friday morning still good?", "Sexta de manhã continua bom?")],
  [18, "user", "2027-01-12T09:58:00-03:00", 129, copy("I’ll send the updated quote today.", "Envio a proposta revisada hoje.")],
  [3, "customer", "2027-01-12T09:46:00-03:00", 202, copy("Can you visit the farm on Friday?", "Dá para visitar a fazenda na sexta?")],
  [12, "agent", "2027-01-12T09:38:00-03:00", 95, copy("I’ll ask Ana to check your inverter.", "Vou pedir à Ana para ver seu inversor.")],
  [19, "user", "2027-01-12T09:21:00-03:00", 187, copy("The quote includes installation.", "A instalação está na proposta.")],
  [4, "agent", "2027-01-12T09:03:00-03:00", 90, copy("How many panels do you have now?", "Quantos painéis você tem hoje?")],
  [13, "user", "2027-01-12T08:43:00-03:00", 120, copy("Thanks, I got the electricity bill.", "Obrigado, recebi a conta de luz.")],
  [22, "customer", "2027-01-11T11:00:00-03:00", 110, copy("Please send the new contract.", "Pode mandar o novo contrato.")],
];

export const financing = {
  chunk_id: 1,
  document_title: copy("Residential financing", "Financiamento residencial"),
  quote: copy(
    "The minimum down payment is 10%. The remaining balance can be paid in up to 72 installments. Applications are reviewed within two business days.",
    "A entrada mínima é de 10%. O saldo pode ser pago em até 72 parcelas. A análise do financiamento sai em 2 dias úteis."),
};

export const marinaMessages = [
  ["customer", "2027-01-12T09:54:00-03:00",
    copy("Hi! I checked my last few bills. We spend about R$ 600 a month on electricity.", "Oi! Olhei as últimas contas. A gente gasta uns R$ 600 por mês com luz.")],
  ["user", "2027-01-12T09:56:00-03:00",
    copy("Thanks, Marina. For your house, we’re looking at around R$ 24,800 for the full system.", "Obrigada, Marina. Para a sua casa, o sistema completo fica em torno de R$ 24.800.")],
  ["customer", "2027-01-12T10:28:00-03:00",
    copy("Can I finance it? How much would I need up front?", "Dá para financiar? Quanto eu teria que dar de entrada?")],
  ["agent", "2027-01-12T10:30:00-03:00",
    copy("You can put down as little as 10% and pay the rest in up to 72 installments. That’s R$ 2,480 up front for this system.", "Você pode dar uma entrada de 10% e pagar o restante em até 72 parcelas. Para esse sistema, a entrada mínima fica em R$ 2.480."), financing],
  ["customer", "2027-01-12T10:37:00-03:00",
    copy("How long does approval take?", "Quanto tempo demora a análise?")],
  ["agent", "2027-01-12T10:38:00-03:00",
    copy("You’ll hear back within two business days.", "Você recebe a resposta em até dois dias úteis."), financing],
  ["customer", "2027-01-12T10:41:00-03:00",
    copy("That works for me. Can you send me a quote?", "Assim fica bom. Pode me mandar uma proposta?")],
];

export const suggestions = [
  [10, 3, copy("Can you send me a quote?", "Pode me mandar uma proposta?")],
  [17, 4, copy("Let’s talk about payment terms.", "Podemos negociar o pagamento?")],
  [3, 2, copy("Can you visit the farm on Friday?", "Dá para visitar a fazenda na sexta?")],
];
