// Approval queue: the list stays separate from the decision, and an approval can be undone.
import { text } from "../lib/i18n.js";
import { contactName } from "../conversations/logic.js";
import { approvalEvent, describeSide, lookup } from "./logic.js";
import { badge, button, h, head, screen } from "./ui.js";

const TABS = [["pending", "Pendentes", "Pending"], ["approved", "Aprovadas", "Approved"], ["rejected", "Recusadas", "Rejected"], ["expired", "Expiradas", "Expired"]];
const EMPTY = {
  pending: ["Nada para aprovar agora.", "Nothing to approve right now."],
  approved: ["Nenhuma proposta aprovada.", "No approved proposals."],
  rejected: ["Nenhuma proposta recusada.", "No rejected proposals."],
  expired: ["Nenhuma proposta expirada.", "No expired proposals."],
};

function proof({ quote, body }) {
  const i = quote ? body.indexOf(quote) : -1;
  return h("blockquote", { class: "cx-proof" },
    h("footer", {}, text("Trecho da mensagem do cliente", "Excerpt from the customer's message")),
    i < 0 ? body : [body.slice(0, i), h("mark", {}, quote), body.slice(i + quote.length)]);
}

export function mountApprovals(root, api) {
  let tab = "pending";
  let selectedId = null;
  let pane = "list";
  const query = typeof matchMedia === "function" ? matchMedia("(max-width: 760px)") : { matches: false };
  const view = screen(root, {
    title: () => text("Aprovações", "Approvals"),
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
      const tabs = h("div", { class: "cx-actions d3-tabs", role: "group", "aria-label": text("Situação", "Status") },
        TABS.map(([id, pt, en]) => button(text(pt, en), {
          "data-key": `tab-${id}`, "aria-pressed": String(tab === id), disabled: busy,
          onclick: () => { tab = id; selectedId = null; pane = "list"; render(); refresh(); },
        })));

      const row = (p) => {
        const name = contactName(p.deal.contact);
        return h("button", {
          type: "button", class: "d3-pick", "data-key": `pick-${p.id}`,
          "aria-current": current && p.id === current.id ? "true" : "false",
          disabled: busy,
          onclick: () => openDetail(p.id),
        }, h("strong", {}, name), h("span", {}, p.deal.title), h("span", {}, describeSide(p.after, names, p.deal.currency)));
      };

      const detail = (p) => {
        const back = narrow && pane === "detail"
          ? button(text("Voltar", "Back"), { "data-key": "approval-back", onclick: backToList })
          : null;
        if (!p) return h("div", { class: "d3-decision" }, back, h("p", { class: "cx-empty" }, text(EMPTY[status][0], EMPTY[status][1])));
        const name = contactName(p.deal.contact);
        const { event, undone } = status === "approved" ? approvalEvent(history[p.deal.id] ?? [], p.id) : {};
        const stateLabel = undone ? badge(text("Desfeita", "Undone"))
          : p.status === "pending" ? badge(text("Agente sugere", "Agent suggests"), "agent")
          : p.status === "approved" ? badge(text("Aprovada", "Approved"), "ok")
          : p.status === "rejected" ? badge(text("Recusada", "Rejected"), "risk")
          : badge(text("Expirada: o negócio mudou", "Expired: the deal changed"));
        const stageMove = p.before && "stage_id" in p.before || p.after && "stage_id" in p.after;
        const decide = (verb, done) => () => {
          if (busy) return;
          act(`${verb}-${p.id}`, () => api[verb](p.id), done);
        };
        return h("article", { class: "d3-decision", "data-status": p.status, "aria-label": text(`Proposta para ${name}`, `Proposal for ${name}`) },
          back,
          h("h2", {}, name, " ", stateLabel),
          h("a", { class: "d3-link", href: `/ficha?id=${p.deal.id}` }, text(`Abrir ficha: ${p.deal.title}`, `Open deal: ${p.deal.title}`)),
          p.deal.conversation_id != null && h("a", { class: "d3-link", href: "/conversas" }, text("Abrir conversa", "Open conversation")),
          h("p", {}, stageMove ? text("Mover para", "Move to") : text("Mudança", "Change")),
          h("div", { class: "cx-diff" },
            h("div", {}, describeSide(p.before, names, p.deal.currency)),
            h("span", { "aria-label": text("passa para", "changes to") }, "→"),
            h("div", {}, describeSide(p.after, names, p.deal.currency))),
          proof(p.evidence),
          p.status === "pending" && h("div", { class: "cx-actions" },
            button(text("Recusar", "Reject"), { "data-key": `reject-${p.id}`, "data-variant": "danger", disabled: busy, onclick: decide("reject", text(`Proposta de ${name} recusada.`, `Proposal for ${name} rejected.`)) }),
            button(text("Aprovar", "Approve"), { "data-key": `approve-${p.id}`, "data-variant": "primary", disabled: busy, onclick: decide("approve", text(`Proposta de ${name} aprovada.`, `Proposal for ${name} approved.`)) })),
          event?.can_undo && h("div", { class: "cx-actions" },
            button(text("Desfazer", "Undo"), { "data-key": `undo-${p.id}`, disabled: busy, onclick: () => act(`undo-${p.id}`, () => api.undo(event.id), text(`Mudança de ${name} desfeita.`, `Change for ${name} undone.`)) })));
      };

      return [
        head(text("Aprovações", "Approvals")),
        tabs,
        status !== tab
          ? !state.alert && h("span", { class: "cx-skeleton", role: "status", "aria-label": text("Carregando", "Loading") })
          : h("div", { class: "d3-split", "data-pane": narrow ? pane : "both" },
              (!narrow || pane === "list") && h("div", { class: "d3-queue-list" }, proposals.length ? proposals.map(row) : h("p", { class: "cx-empty" }, text(EMPTY[status][0], EMPTY[status][1]))),
              (!narrow || pane === "detail") && detail(current)),
      ];
    },
  });
  const onWidth = () => { pane = "list"; view.render(); };
  query.addEventListener?.("change", onWidth);
  const stop = view.destroy;
  view.destroy = () => { query.removeEventListener?.("change", onWidth); stop(); };
  return view;
}
