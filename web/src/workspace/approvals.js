import { crmHref } from "../nav.js";
// Approval queue: the list stays separate from the decision, and an approval can be undone.
import { dateTime, money } from "../lib/display-format.js";

import { approvalEvent, describeSide, lookup, queueChange, splitQuote } from "./logic.js";
import { badge, button, h, head, screen } from "./ui.js";
import { initials } from "../conversations/view.js";

const contactName = (contact) => contact.name.trim() || contact.phone || "Unnamed contact";

function avatar(name) {
  const letters = initials(name) || "?";
  const palette = (letters.codePointAt(0) + (letters.codePointAt(1) ?? 0)) % 4;
  return h("span", { class: "cx-avatar", "data-palette": palette, "aria-hidden": "true" }, letters);
}

function stageBox(side, names, currency) {
  return side && "stage_id" in side && Object.keys(side).length === 1
    ? names.stage(side.stage_id) : describeSide(side, names, currency);
}

function dealFacts(deal, names) {
  const fact = (label, value) => h("div", {}, h("dt", {}, label), h("dd", {}, value));
  return h("dl", { class: "agent-facts" },
    fact("Deal value", money(deal.value_cents, deal.currency)),
    fact("Owner", deal.owner_id == null ? "Unassigned" : names.user(deal.owner_id)),
    fact("Next task", deal.next_task_due_at ? dateTime(deal.next_task_due_at) : "No task"));
}

const TABS = [["pending", "Pending"], ["approved", "Approved"], ["rejected", "Rejected"], ["expired", "Expired"]];
const EMPTY = {
  pending: "Nothing to approve right now.",
  approved: "No approved proposals.",
  rejected: "No rejected proposals.",
  expired: "No expired proposals.",
};

function proof(evidence) {
  const parts = splitQuote(evidence?.body, evidence?.quote);
  const marked = parts.quote
    ? [parts.before, h("mark", {}, parts.quote), parts.after]
    : parts.before;
  return h("blockquote", { class: "cx-proof" },
    h("footer", {}, "Customer message"),
    marked);
}

const STATUSES = new Set(["pending", "approved", "rejected", "expired"]);

function opening() {
  const params = new URLSearchParams(location.search);
  const status = params.get("status");
  const raw = params.get("id");
  const id = raw && /^[1-9]\d{0,15}$/.test(raw) ? Number(raw) : null;
  let tab = "pending";
  if (status && STATUSES.has(status)) tab = status;
  else if (params.get("view") === "history") tab = "approved";
  return { tab, selectedId: id };
}

export function mountApprovals(root, api) {
  const start = opening();
  let tab = start.tab;
  let selectedId = start.selectedId;
  let pane = selectedId ? "detail" : "list";
  const query = typeof matchMedia === "function" ? matchMedia("(max-width: 760px)") : { matches: false };
  const view = screen(root, {
    title: () => "Agent",
    api,
    async load() {
      const status = tab;
      const [proposals, board] = await Promise.all([api.listProposals(status), api.board()]);
      const history = {};
      if (status === "approved") {
        const ids = [...new Set(proposals.map((p) => p.deal.id))];
        const details = await Promise.all(ids.map((id) => api.dealDetail(id).catch((err) => {
          if (err?.status !== 404) throw err;
          return { events: [] };
        })));
        ids.forEach((id, i) => { history[id] = details[i].events; });
      }
      return { status, proposals, names: lookup(board), history };
    },
    draw(state, { act, render, refresh }) {
      const { status, proposals, names, history } = state.data;
      const busy = state.busy !== null;
      const narrow = query.matches;
      const found = proposals.find((p) => p.id === selectedId) ?? null;
      const current = narrow && pane !== "detail" ? found : (found ?? proposals[0] ?? null);
      if (status === tab && current) selectedId = current.id;
      const openDetail = (id) => {
        selectedId = id;
        if (query.matches) pane = "detail";
        render();
        if (query.matches) root.querySelector('[data-key="approval-back"]')?.focus();
      };
      const backToList = () => {
        const id = selectedId;
        pane = "list";
        render();
        (root.querySelector(`[data-key="pick-${id}"]`) ?? root.querySelector('[data-key="title"]'))?.focus();
      };
      const tabs = h("div", { class: "cx-actions workspace-tabs", role: "group", "aria-label": "Status" },
        TABS.map(([id, title]) => button(title, {
          "data-key": `tab-${id}`, "aria-pressed": String(tab === id), disabled: busy,
          onclick: () => { tab = id; selectedId = null; pane = "list"; render(); refresh(); },
        })));

      const row = (p) => {
        const name = contactName(p.deal.contact);
        return h("button", {
          type: "button", class: "workspace-pick", "data-key": `pick-${p.id}`,
          "aria-current": current && p.id === current.id ? "true" : "false",
          disabled: busy,
          onclick: () => openDetail(p.id),
        }, avatar(name), h("span", { class: "workspace-pick-copy" },
          h("strong", {}, name), h("span", {}, `${p.deal.title} · ${money(p.deal.value_cents, p.deal.currency)}`),
          h("span", { class: "workspace-change" }, queueChange(p.before, p.after, names, p.deal.currency)),
          h("span", { class: "agent-preview" }, p.evidence?.body)));
      };

      const detail = (p) => {
        const back = narrow && pane === "detail"
          ? button("Back", { "data-key": "approval-back", onclick: backToList })
          : null;
        if (!p) return h("div", { class: "workspace-decision" }, back, h("p", { class: "cx-empty" }, EMPTY[status]));
        const name = contactName(p.deal.contact);
        const { event, undone } = status === "approved" ? approvalEvent(history[p.deal.id] ?? [], p.id) : {};
        const stateLabel = undone ? badge("Undone")
          : p.status === "pending" ? badge("Agent suggests", "agent")
          : p.status === "approved" ? badge("Approved", "ok")
          : p.status === "rejected" ? badge("Rejected", "risk")
          : badge("Expired: the deal changed");
        const stageMove = p.before && "stage_id" in p.before || p.after && "stage_id" in p.after;
        const returnFocus = (key) => {
          if (root.querySelector(`[data-key="${key}"]`)) return;
          const here = document.activeElement;
          if (here && here !== document.body && root.contains(here) && here.dataset.key && here.dataset.key !== "title") return;
          const next = root.querySelector('[data-key="approval-back"]')
            ?? root.querySelector('.workspace-pick[aria-current="true"]')
            ?? root.querySelector(".workspace-pick")
            ?? root.querySelector(`[data-key="tab-${tab}"]`)
            ?? root.querySelector('[data-key="title"]');
          next?.focus();
        };
        const decide = (verb, done) => async () => {
          if (busy) return;
          const key = `${verb}-${p.id}`;
          await act(key, async () => {
            await api[verb](p.id);
            selectedId = proposals[proposals.indexOf(p) + 1]?.id ?? null;
          }, done);
          returnFocus(key);
        };
        const undo = () => async () => {
          if (busy) return;
          const key = `undo-${p.id}`;
          await act(key, () => api.undo(event.id), `Change for ${name} undone.`);
          returnFocus(key);
        };
        const talk = p.deal.conversation_id != null
          ? h("a", { class: "workspace-link", href: crmHref(`/conversations?id=${p.deal.conversation_id}`) }, "Open conversation")
          : null;
        const dealName = p.deal.title || "Deal";
        const dealLabel = `Open deal: ${dealName}`;
        const links = h("div", { class: "workspace-links" },
          h("a", { class: "workspace-link", href: crmHref(`/deal?id=${p.deal.id}`), title: dealLabel, "aria-label": dealLabel }, dealName),
          talk);
        const actions = p.status === "pending"
          ? h("div", { class: "cx-actions workspace-decide" },
            button("Approve", { "aria-keyshortcuts": "Alt+A", title: "Approve (Alt+A)", "data-key": `approve-${p.id}`, "data-variant": "primary", disabled: busy, onclick: decide("approve", `Proposal for ${name} approved.`) }),
            button("Reject", { "aria-keyshortcuts": "Alt+R", title: "Reject (Alt+R)", "data-key": `reject-${p.id}`, "data-variant": "danger", disabled: busy, onclick: decide("reject", `Proposal for ${name} rejected.`) }))
          : event?.can_undo
            ? h("div", { class: "cx-actions workspace-decide" },
              button("Undo", { "data-key": `undo-${p.id}`, disabled: busy, onclick: undo() }))
            : null;
        return h("article", { class: "workspace-decision", "data-status": p.status, "aria-label": `Proposal for ${name}` },
          back,
          h("div", { class: "workspace-who" },
            avatar(name),
            h("div", { class: "agent-identity" }, h("h2", {}, name, " ", stateLabel), links)),
          dealFacts(p.deal, names),
          h("time", { class: "agent-time", datetime: p.created_at }, `Suggested ${dateTime(p.created_at)}`),
          h("p", { class: "workspace-move" }, stageMove ? "Suggested stage change" : "Suggested change"),
          h("div", { class: "cx-diff" },
            h("div", {}, stageBox(p.before, names, p.deal.currency)),
            h("span", { "aria-label": "changes to" }, "→"),
            h("div", {}, stageBox(p.after, names, p.deal.currency))),
          h("div", { class: "workspace-proof-block" },
            proof(p.evidence),
            actions),
          p.status === "pending" && h("div", { class: "agent-shortcuts" },
            h("kbd", {}, "Alt + A"), " Approve", h("kbd", {}, "Alt + R"), " Reject"));
      };

      const emptyCopy = EMPTY[status];
      return [
        head("Agent", status === tab && badge(`${proposals.length} ${status}`, status === "pending" ? "agent" : undefined)),
        tabs,
        status !== tab
          ? !state.alert && h("span", { class: "cx-skeleton", role: "status", "aria-label": "Loading" })
          : proposals.length
            ? h("div", { class: "workspace-split", "data-pane": narrow ? pane : "both" },
                (!narrow || pane === "list") && h("div", { class: "workspace-queue-list" }, proposals.map(row)),
                (!narrow || pane === "detail") && detail(current))
            : h("p", { class: "cx-empty" }, emptyCopy),
      ];
    },
  });
  function onShortcut(e) {
    if (!e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || e.repeat || e.isComposing) return;
    const action = { a: "approve", r: "reject" }[e.key.toLowerCase()];
    if (!action) return;
    const target = root.querySelector(`.workspace-decision button[data-key^="${action}-"]:not(:disabled)`);
    if (target) { e.preventDefault(); target.click(); }
  }
  root.addEventListener("keydown", onShortcut);
  const onWidth = () => { pane = "list"; view.render(); };
  query.addEventListener?.("change", onWidth);
  const stop = view.destroy;
  view.destroy = () => { root.removeEventListener("keydown", onShortcut); query.removeEventListener?.("change", onWidth); stop(); };
  return view;
}
