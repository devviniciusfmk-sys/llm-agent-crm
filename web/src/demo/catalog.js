// The full application and the browser use the same Example Solar catalog.
// Card rows contain contact, product, dollars, stage, owner and days in stage.
import catalog from "./catalog.json" with { type: "json" };

export const { referenceTime, users, stages, cards, tasks, chats, openings, firstReplies, financing, suggestions } = catalog;
export const quoteConversation = catalog.quoteConversation.map(([author, time, text, cited, summary]) =>
  [author, time, text, cited ? financing : null, summary]);
