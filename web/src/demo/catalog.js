export const stages = [
  { id: 1, key: "new", name: "New", kind: "open" },
  { id: 2, key: "qualifying", name: "Qualifying", kind: "open" },
  { id: 3, key: "proposal", name: "Proposal", kind: "open" },
  { id: 4, key: "negotiation", name: "Negotiation", kind: "open" },
  { id: 5, key: "won", name: "Won", kind: "won" },
  { id: 6, key: "lost", name: "Lost", kind: "lost" },
];

export const users = [
  { id: 1, name: "Morgan Ellis", role: "manager" },
  { id: 2, name: "Avery Reed", role: "seller" },
  { id: 3, name: "Ben Carter", role: "seller" },
];

const commercial = "Commercial solar";
const residential = "Residential solar";
const farm = "Farm solar";
const system = "System expansion";
const annual = "Annual maintenance";

// Contact, product, price in US dollars, stage, owner and days in stage.
export const cards = [
  ["Noah Walker", commercial, 36500, 1, 3, 0],
  ["Grace Kim", residential, 19200, 1, 2, 1],
  ["Wyatt Turner", farm, 41800, 1, 3, 1],
  ["Priya Shah", system, 12800, 1, 2, 2],
  ["Marcus Bell", annual, 2400, 1, 2, 2],
  ["Leah Nguyen", residential, 23600, 1, 3, 2],
  ["Miles Cooper", residential, 18200, 1, 3, 2],
  ["Jasmine Ortiz", commercial, 39600, 1, 2, 3],
  ["Owen Price", residential, 21300, 1, 3, 3],
  ["Maya Brooks", residential, 24800, 2, 2, 2],
  ["Caleb Foster", commercial, 48500, 2, 3, 3],
  ["Nora Chen", system, 11600, 2, 2, 1],
  ["Eli Rivera", residential, 21600, 2, 3, 3],
  ["Hazel Morgan", farm, 34400, 2, 2, 4],
  ["Daniel Park", commercial, 56300, 2, 3, 5],
  ["Zoe Mitchell", residential, 26100, 2, 2, 6],
  ["Adrian Hayes", farm, 53200, 3, 3, 4],
  ["Sophie Carter", residential, 27800, 3, 2, 2],
  ["Theo Bennett", commercial, 38900, 3, 2, 5],
  ["Rachel Kimball", system, 14800, 3, 3, 6],
  ["Blake Sullivan", residential, 25500, 3, 2, 7],
  ["Helen Wallace", commercial, 57500, 4, 3, 5],
  ["Isaac Lewis", residential, 29200, 4, 2, 4],
  ["Tessa Grant", system, 9800, 4, 3, 3],
  ["Ruby Sanders", residential, 22700, 5, 2, 2],
  ["Jordan Pierce", commercial, 46200, 5, 3, 4],
  ["Alice Wright", annual, 3200, 5, 3, 6],
  ["Graham Scott", farm, 41000, 5, 2, 7],
  ["Dawn Miller", system, 11700, 6, 3, 7],
  ["Emmett Lane", residential, 22400, 6, 2, 9],
];

export const tasks = [
  [22, "2027-01-11T16:00:00-06:00", "Send revised contract"],
  [11, "2027-01-12T09:00:00-06:00", "Confirm site visit"],
  [10, "2027-01-12T11:00:00-06:00", "Draft solar quote"],
  [1, "2027-01-12T11:30:00-06:00", "Call about roof size"],
  [17, "2027-01-12T13:30:00-06:00", "Discuss payment terms"],
  [2, "2027-01-12T14:00:00-06:00", "Request energy bill"],
  [18, "2027-01-12T15:30:00-06:00", "Update quote"],
  [12, "2027-01-13T09:30:00-06:00", "Review inverter specs"],
  [3, "2027-01-13T10:00:00-06:00", "Check site access"],
  [19, "2027-01-13T11:00:00-06:00", "Call purchasing"],
  [4, "2027-01-13T14:00:00-06:00", "Confirm panel count"],
  [10, "2027-01-13T14:00:00-06:00", "Follow up on financing"],
  [13, "2027-01-13T16:00:00-06:00", "Review energy bill"],
  [20, "2027-01-14T14:00:00-06:00", "Check availability"],
];

// Deal, last author, last message time, first reply in seconds, last message, optional activity summary.
export const chats = [
  [10, "customer", "2027-01-12T10:41:00-06:00", 120, "That works for me. Can you send me a quote?"],
  [1, "customer", "2027-01-12T10:35:00-06:00", 83, "Do you install on metal roofs?"],
  [17, "customer", "2027-01-12T10:29:00-06:00", 167, "Let’s talk about payment terms."],
  [2, "agent", "2027-01-12T10:24:00-06:00", 71, "Could you share a recent bill?", "Asked for a recent energy bill"],
  [11, "user", "2027-01-12T10:12:00-06:00", 143, "Is Friday morning still good?"],
  [18, "user", "2027-01-12T09:58:00-06:00", 129, "I’ll send the updated quote today."],
  [3, "customer", "2027-01-12T09:46:00-06:00", 202, "Can you visit the farm on Friday?"],
  [12, "agent", "2027-01-12T09:38:00-06:00", 95, "I’ll ask Avery to check your inverter."],
  [19, "user", "2027-01-12T09:21:00-06:00", 187, "The quote includes installation."],
  [4, "agent", "2027-01-12T09:03:00-06:00", 90, "How many panels do you have now?"],
  [13, "user", "2027-01-12T08:43:00-06:00", 120, "Thanks, I got the electricity bill."],
  [22, "customer", "2027-01-11T11:00:00-06:00", 110, "Please send the new contract."],
];

export const financing = {
  chunk_id: 1,
  document_title: "Residential financing",
  quote: "The minimum down payment is 10%. The remaining balance can be paid in up to 72 monthly payments. Applications are reviewed within two business days.",
};

export const quoteConversation = [
  ["customer", "2027-01-12T09:54:00-06:00",
    "Hi! I checked my last few bills. We spend about $600 a month on electricity."],
  ["user", "2027-01-12T09:56:00-06:00",
    "Thanks, Maya. For your house, we’re looking at around $24,800 for the full system.", null, "Sent an estimate to Maya"],
  ["customer", "2027-01-12T10:28:00-06:00",
    "Can I finance it? How much would I need up front?"],
  ["agent", "2027-01-12T10:30:00-06:00",
    "You can put down as little as 10% and pay the rest in up to 72 monthly payments. That’s $2,480 up front for this system.",
    financing, "Explained the down payment"],
  ["customer", "2027-01-12T10:37:00-06:00",
    "How long does approval take?"],
  ["agent", "2027-01-12T10:38:00-06:00",
    "You’ll hear back within two business days.", financing, "Replied about financing approval"],
  ["customer", "2027-01-12T10:41:00-06:00",
    "That works for me. Can you send me a quote?"],
];

export const suggestions = [
  [10, 3, "Can you send me a quote?"],
  [17, 4, "Let’s talk about payment terms."],
  [3, 2, "Can you visit the farm on Friday?"],
];
