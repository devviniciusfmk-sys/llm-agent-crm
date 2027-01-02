import { crmHref } from "../nav.js";
// Contact card: who, the deal, follow-up tasks and the history with undo.
import { contactName } from "../conversations/logic.js";
import { dateTime, describeEvent, lookup, money, quoteForEvent, toIso } from "./logic.js";
import { badge, button, h, head, screen } from "./ui.js";

export function mountDeal(root, api, { id, tab, now = () => Date.now() } = {}) {
  const draft = { title: "", due: "" };
  let confirming = null; // undoing "created" archives the card, so it asks twice
  let openedTab = false;

  return screen(root, {
    title: () => (id ? "Deal" : "Deals"),
    api,
    async load() {
      const board = await api.board();
      if (!id) return { board, quotes: [] };
      try {
        const detail = await api.dealDetail(id);
        let quotes = null;
        try {
          const approved = await api.listProposals("approved");
          quotes = Array.isArray(approved) ? approved : [];
        } catch {
          quotes = null;
        }
        return { board, detail, quotes };
      } catch (err) {
        if (err?.status !== 404) throw err;
        return { board, gone: true, quotes: [] };
      }
    },
    draw(state, { act, render }) {
      const { board, detail, gone, quotes } = state.data;
      const names = lookup(board);
      const busy = state.busy !== null;
      if (!id) {
        const deals = board.stages.flatMap((s) => s.deals);
        return [
          head("Deals"),
          deals.length
            ? h("ul", { class: "cx-list workspace-list" }, deals.map((d) => h("li", {},
                h("a", { class: "workspace-row", href: crmHref(`/deal?id=${d.id}`) },
                  h("strong", {}, contactName(d.contact)), h("span", {}, `${d.title} · ${names.stage(d.stage_id)}`),
                  h("span", { class: "cx-num" }, money(d.value_cents, d.currency))))))
            : h("p", { class: "cx-empty" }, "No deals yet."),
        ];
      }
      const back = h("a", { class: "cx-btn", href: crmHref("/pipeline") }, "Back to pipeline");
      if (gone) return [head("Deal", back), h("p", { class: "cx-empty" }, "Deal unavailable or access denied.")];

      const { deal, events, tasks } = detail;
      const { contact } = deal;
      const field = (label, value) => [h("dt", {}, label), h("dd", {}, value)];
      const info = h("section", { class: "workspace-panel", "aria-label": "Contact and deal" },
        h("h2", {}, deal.title, contact.opted_out && [" ", badge("Opted out", "risk")]),
        h("dl", {},
          field("Phone", contact.phone ?? "No phone"),
          field("Stage", names.stage(deal.stage_id)),
          field("Value", money(deal.value_cents, deal.currency)),
          field("Owner", names.user(deal.owner_id))),
        h("div", { class: "cx-actions" },
          deal.conversation_id != null && h("a", { class: "cx-btn", href: crmHref(`/conversations?id=${deal.conversation_id}`) }, "Open conversation"),
          deal.pending_proposals > 0 && h("a", { class: "cx-btn", href: crmHref("/agent") }, `${deal.pending_proposals} to approve`)));

      const addTask = (e) => {
        e.preventDefault();
        const title = draft.title.trim();
        const due_at = toIso(draft.due);
        if (!title || !due_at) return;
        act("task-new", async () => {
          await api.createTask(deal.id, { title, due_at });
          draft.title = draft.due = "";
        }, "Task created.");
      };
      const todo = h("section", { class: "workspace-panel", "aria-label": "Tasks", id: "deal-tasks", tabindex: "-1" },
        h("h2", {}, "Follow-up tasks"),
        tasks.length ? h("ul", { class: "workspace-items" }, tasks.map((t) => {
          const late = !t.done_at && new Date(t.due_at).getTime() < now();
          return h("li", {},
            h("div", {}, h("strong", {}, t.title), h("small", {}, `${dateTime(t.due_at)}${t.created_by === "agent" ? " · created by the agent" : ""}`)),
            t.done_at ? badge("Done", "ok") : [
              late && badge("Overdue", "risk"),
              button("Complete", { "data-key": `done-${t.id}`, "aria-label": `Complete: ${t.title}`, disabled: busy, onclick: () => act(`done-${t.id}`, () => api.finishTask(t.id), "Task completed.") }),
            ]);
        })) : h("p", { class: "cx-empty" }, "No tasks yet."),
        h("form", { class: "workspace-form", onsubmit: addTask },
          h("label", {}, "New task", h("input", { type: "text", "data-key": "task-title", required: true, maxlength: "200", value: draft.title, oninput: (e) => { draft.title = e.target.value; } })),
          h("label", {}, "Due date", h("input", { type: "datetime-local", "data-key": "task-due", required: true, value: draft.due, oninput: (e) => { draft.due = e.target.value; } })),
          h("button", { type: "submit", class: "cx-btn", "data-key": "task-add", disabled: busy }, "Create task")));

      const undo = (event) => {
        if (event.action === "created" && confirming !== event.id) { confirming = event.id; render(); return; }
        confirming = null;
        act(`undo-${event.id}`, () => api.undo(event.id), "Change undone.");
      };
      const history = h("section", { class: "workspace-panel", "aria-label": "History" },
        h("h2", {}, "History"),
        h("ol", { class: "workspace-items" }, [...events].reverse().map((event) => {
          const told = describeEvent(event, names, deal.currency);
          const quote = quotes == null ? "" : quoteForEvent(event, quotes, deal.id);
          return h("li", {},
            h("div", {},
              h("strong", {}, told.title), " ", event.actor === "agent" && badge("Agent", "agent"), told.approved && badge("Approved", "ok"),
              told.detail && h("p", {}, told.detail),
              quote && h("blockquote", { class: "cx-proof" }, h("p", {}, quote)),
              h("small", {}, `${told.who} · ${dateTime(event.created_at)}`)),
            event.can_undo && button(confirming === event.id ? "Confirm: remove from the board" : "Undo", {
              "data-key": `undo-${event.id}`, disabled: busy,
              "data-variant": confirming === event.id ? "danger" : null, onclick: () => undo(event),
            }));
        })));

      if (tab === "tasks" && !openedTab) {
        openedTab = true;
        queueMicrotask(() => {
          const node = root.querySelector("#deal-tasks");
          node?.scrollIntoView({ block: "start" });
          if (node instanceof HTMLElement) node.focus({ preventScroll: true });
        });
      }
      return [head(contactName(contact), back), h("div", { class: "workspace-deal" }, h("div", {}, info, todo), history)];
    },
  });
}
